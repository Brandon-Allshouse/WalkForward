"""When is the newest good backup too old?"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from tests.backup.conftest import PASSWORD, SECRETS
from walkforward.backup.crypt import BackupError
from walkforward.backup.state import (
    LastBackup,
    last_due,
    load_last,
    password_of,
    save_last,
    switched_on,
    too_old,
)
from walkforward.config import SystemConfig
from walkforward.secrets import Secrets

NY = ZoneInfo("America/New_York")


def ny(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2027, 1, day, hour, minute, tzinfo=NY)  # 2027-01-04 is a Monday


def test_off_by_default(system: SystemConfig) -> None:
    assert not switched_on(Secrets())
    assert not switched_on(Secrets.model_validate({"backup_dir": " "}))
    assert switched_on(SECRETS)
    assert password_of(SECRETS, system.backup) == PASSWORD
    assert PASSWORD not in repr(SECRETS)


def test_half_a_setup_or_a_weak_password_is_an_error(system: SystemConfig) -> None:
    for values, why in (
        ({"backup_dir": "C:/x"}, "BACKUP_PASSWORD is not set"),
        ({"backup_password": PASSWORD}, "BACKUP_DIR is not set"),
        ({"backup_dir": "C:/x", "backup_password": "short"}, "too weak"),
    ):
        secrets = Secrets.model_validate(values)
        assert switched_on(secrets)
        with pytest.raises(BackupError, match=why):
            password_of(secrets, system.backup)


def test_last_due(system: SystemConfig) -> None:
    def due(now: datetime) -> datetime:
        return last_due(system.backup, "America/New_York", now)

    assert due(ny(5, 18, 15)) == ny(5, 18, 15)
    assert due(ny(5, 18, 14)) == ny(4, 18, 15)
    assert due(ny(9, 23)) == ny(8, 18, 15)  # Saturday: Friday's
    assert due(ny(10, 19)) == ny(10, 18, 15)  # Sunday has one


def test_too_old(system: SystemConfig) -> None:
    def saved(at: datetime) -> None:
        save_last(system.backup, LastBackup("n", at, "daily", 1, {"r": {"trials": 1}}))

    assert too_old(system, ny(5, 20, 30)) == "there is no good backup yet"
    saved(ny(4, 18, 16))
    assert load_last(system.backup) == LastBackup("n", ny(4, 18, 16), "daily", 1, {"r": {"trials": 1}})
    assert too_old(system, ny(4, 20, 30)) is None
    assert too_old(system, ny(5, 20, 0)) is None  # 25.7 hours
    assert too_old(system, ny(5, 20, 30)) == "the newest good backup is 26 hours old (n)"
    saved(ny(8, 18, 16))  # Friday evening
    assert too_old(system, ny(9, 20, 30)) is None  # no backup is due on Saturday
    assert too_old(system, ny(10, 18, 30)) is None
    assert too_old(system, ny(10, 20, 30)) == "the newest good backup is 50 hours old (n)"
    saved(ny(5, 15, 0))  # by hand on Tuesday afternoon, then the evening's failed: not 26 hours old yet
    assert too_old(system, ny(5, 20, 30)) is None
    assert too_old(system, ny(5, 15, 0).astimezone(UTC) + timedelta(hours=30)) is not None
    saved(ny(20, 18, 16))
    assert too_old(system, ny(5, 20, 30)) == (
        "the last good backup is dated in the future (n): is the clock right?"
    )


def test_a_damaged_state_file_is_an_error(system: SystemConfig) -> None:
    path = Path(system.backup.state_file)
    path.parent.mkdir()
    for text in ("{", "{}", '{"at": "2027-01-01T00:00:00+00:00", "x": 1}'):
        path.write_text(text)
        with pytest.raises(BackupError, match="is damaged"):
            load_last(system.backup)
        assert "is damaged" in str(too_old(system, ny(5, 20, 30)))
