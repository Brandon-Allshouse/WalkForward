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
    fred_api_key: SecretStr | None = None
    sec_user_agent: SecretStr | None = None

    def require(self, field: str) -> str:
        """Return the plain value of `field`, or raise naming the variable to set."""
        value: SecretStr | None = getattr(self, field)
        if value is None or not value.get_secret_value().strip():
            var = field.upper()
            raise MissingSecretError(f"{var} is not set: add it to .env (see .env.example)")
        return value.get_secret_value().strip()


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
