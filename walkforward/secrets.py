"""Load API keys from `.env` and the environment without ever exposing them (SPEC §3.4).

Values are wrapped in pydantic `SecretStr`, so printing or logging a `Secrets`
object shows `**********`. Error messages name the missing variable, never a value.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, SecretStr

DEFAULT_ENV_FILE = Path(".env")


class MissingSecretError(RuntimeError):
    """A required key is not set."""


class Secrets(BaseModel):
    """API keys. Live-trading keys are deliberately absent: they never live in `.env` (§12.1)."""

    model_config = ConfigDict(frozen=True)

    alpaca_api_key: SecretStr | None = None
    alpaca_secret_key: SecretStr | None = None
    sec_user_agent: SecretStr | None = None
    alpaca_intraday_api_key: SecretStr | None = None  # second paper account (intraday sleeve)
    alpaca_intraday_secret_key: SecretStr | None = None
    alpaca_model_api_key: SecretStr | None = None  # third paper account (live model sleeve)
    alpaca_model_secret_key: SecretStr | None = None
    alpaca_week_api_key: SecretStr | None = None  # $1,000 paper account (municipal New Year sleeve)
    alpaca_week_secret_key: SecretStr | None = None
    discord_webhook_url: SecretStr | None = None
    telegram_bot_token: SecretStr | None = None
    telegram_chat_id: SecretStr | None = None
    backup_dir: SecretStr | None = None  # the host's folder; the containers see it at backup.mount
    backup_password: SecretStr | None = None

    def require(self, field: str) -> str:
        """Return the plain value of `field`, or raise naming the variable to set."""
        value: SecretStr | None = getattr(self, field)
        if value is None or not value.get_secret_value().strip():
            var = field.upper()
            raise MissingSecretError(f"{var} is not set: add it to .env (see .env.example)")
        return value.get_secret_value().strip()

    def get(self, field: str) -> str | None:
        """The plain value of `field`, or None if it is unset or blank."""
        value: SecretStr | None = getattr(self, field)
        if value is None or not value.get_secret_value().strip():
            return None
        return value.get_secret_value().strip()

    def alpaca_keys(self, prefix: str) -> tuple[str, str] | None:
        """The (key id, secret) pair named `<prefix>_API_KEY` / `<prefix>_SECRET_KEY`, or None if unset."""
        base = prefix.lower()
        if f"{base}_api_key" not in type(self).model_fields:
            raise ValueError(f"unknown Alpaca key prefix {prefix!r}")
        key, secret = self.get(f"{base}_api_key"), self.get(f"{base}_secret_key")
        return (key, secret) if key and secret else None


def load_secrets(env_file: Path = DEFAULT_ENV_FILE) -> Secrets:
    """Read `env_file` (if present), letting real environment variables take precedence."""
    values: dict[str, str | None] = dict(dotenv_values(env_file)) if env_file.exists() else {}
    fields = Secrets.model_fields
    data: dict[str, str] = {}
    for name in fields:
        raw = os.environ.get(name.upper(), values.get(name.upper()))
        if raw is not None and raw.strip():
            data[name] = raw.strip()
    return Secrets.model_validate(data)
