"""What is known about the last good backup, in one small file: for the row counts and for the age check.

The retrainer writes it after a backup was written and read back; the runner reads it (`too_old`), so a
backup service that is down is noticed by another one.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from walkforward.backup.crypt import BackupError, check_password
from walkforward.backup.databases import Counts
from walkforward.config import BackupConfig, SystemConfig
from walkforward.secrets import Secrets

DAY_HOURS = 24
CLOCK_SLACK = timedelta(minutes=10)  # a date further ahead than this is wrong
_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@dataclass(frozen=True)
class LastBackup:
    name: str
    at: datetime  # when its data was read
    kind: str
    size: int
    databases: dict[str, Counts] = field(default_factory=dict)


def switched_on(secrets: Secrets) -> bool:
    """Has the owner set anything? Neither the folder nor the password: backups are off."""
    return secrets.get("backup_dir") is not None or secrets.get("backup_password") is not None


def password_of(secrets: Secrets, cfg: BackupConfig) -> str:
    """The password, if both settings are there and it is good enough."""
    password = secrets.get("backup_password")
    if secrets.get("backup_dir") is None or password is None:
        missing = "BACKUP_DIR" if password is not None else "BACKUP_PASSWORD"
        raise BackupError(f"{missing} is not set in .env: backups need the folder and the password")
    check_password(password, cfg.min_password_length)
    return password


def load_last(cfg: BackupConfig) -> LastBackup | None:
    path = Path(cfg.state_file)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return LastBackup(**{**data, "at": datetime.fromisoformat(data["at"])})
    except (ValueError, TypeError, KeyError) as exc:
        raise BackupError(
            f"{path} is damaged. Nothing to do by hand: the next backup compares with the newest archive "
            "instead and writes the file again"
        ) from exc


def save_last(cfg: BackupConfig, last: LastBackup) -> None:
    path = Path(cfg.state_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({**asdict(last), "at": last.at.isoformat()}), encoding="utf-8")
    tmp.replace(path)


def last_due(cfg: BackupConfig, timezone: str, now: datetime) -> datetime:
    """The newest scheduled backup time at or before `now`: weekdays and one day of the weekend."""
    tz = ZoneInfo(timezone)
    day = now.astimezone(tz).date()
    while True:
        due = datetime.combine(day, cfg.run_at, tzinfo=tz)
        name = _WEEKDAYS[day.weekday()]
        if due <= now and (day.weekday() < 5 or name == cfg.weekend_day):
            return due
        day -= timedelta(days=1)


def too_old(system: SystemConfig, now: datetime) -> str | None:
    """Why the newest good backup is too old, or None. Older than `max_age_hours`, but the day of the weekend
    without a backup doesn't count: a scheduled one must have been missed as well."""
    cfg = system.backup
    try:
        last = load_last(cfg)
    except BackupError as exc:
        return str(exc)
    if last is None:
        return "there is no good backup yet"
    if last.at > now + CLOCK_SLACK:
        return f"the last good backup is dated in the future ({last.name}): is the clock right?"
    slack = timedelta(hours=cfg.max_age_hours - DAY_HOURS)
    age = now - last.at
    if age <= timedelta(hours=cfg.max_age_hours):
        return None
    if last.at >= last_due(cfg, system.paper.timezone, now - slack):
        return None
    return f"the newest good backup is {age.total_seconds() / 3600:.0f} hours old ({last.name})"
