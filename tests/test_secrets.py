"""Tests for loading API keys without exposing them."""

from __future__ import annotations

from pathlib import Path

import pytest

from walkforward.secrets import MissingSecretError, Secrets, load_secrets


def test_load_from_env_file_and_environment_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "ALPACA_API_KEY=file-key\nALPACA_SECRET_KEY=file-secret  \nSEC_USER_AGENT=\nFRED_API_KEY=left-over\n"
    )
    monkeypatch.setenv("ALPACA_API_KEY", "env-key")
    monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    s = load_secrets(env)
    assert s.require("alpaca_api_key") == "env-key"
    assert s.require("alpaca_secret_key") == "file-secret"
    assert s.sec_user_agent is None
    assert "fred_api_key" not in s.model_dump()  # a key we no longer use is ignored, not an error


def test_missing_file_and_missing_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("ALPACA_API_KEY", "ALPACA_SECRET_KEY", "SEC_USER_AGENT"):
        monkeypatch.delenv(var, raising=False)
    s = load_secrets(tmp_path / "nope.env")
    with pytest.raises(MissingSecretError, match=r"ALPACA_API_KEY is not set: add it to \.env"):
        s.require("alpaca_api_key")


def test_values_never_shown() -> None:
    s = Secrets.model_validate({"alpaca_api_key": "PKSECRETVALUE", "alpaca_secret_key": "abc123"})
    for text in (repr(s), str(s), s.model_dump_json()):
        assert "PKSECRETVALUE" not in text
        assert "abc123" not in text


def test_blank_value_counts_as_missing() -> None:
    s = Secrets.model_validate({"alpaca_api_key": "   "})
    with pytest.raises(MissingSecretError):
        s.require("alpaca_api_key")


def test_get_and_alpaca_keys_by_prefix() -> None:
    s = Secrets.model_validate(
        {
            "alpaca_api_key": "k1",
            "alpaca_secret_key": "s1",
            "alpaca_intraday_api_key": "k2",
            "sec_user_agent": " ",
        }
    )
    assert s.get("sec_user_agent") is None
    assert s.get("alpaca_api_key") == "k1"
    assert s.alpaca_keys("ALPACA") == ("k1", "s1")
    assert s.alpaca_keys("ALPACA_INTRADAY") is None  # secret missing
    assert s.alpaca_keys("ALPACA_WEEK") is None  # a sleeve without keys: shadow only, not an error
    with pytest.raises(ValueError, match="unknown Alpaca key prefix"):
        s.alpaca_keys("ALPACA_LIVE")
