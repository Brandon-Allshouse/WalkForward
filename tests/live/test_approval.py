"""Live approval file: parsing, expiry and version checks."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from walkforward.live.approval import ApprovalError, check_approval, load_approval

GOOD = """
strategy_version: xs_reversal_long@abc123
model_version: null
capital_cap: 1000
expires: 2027-02-01
approved_by: human
approved_at: 2027-01-01T10:00:00
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "live_approval.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_load_and_check(tmp_path: Path) -> None:
    approval = load_approval(write(tmp_path, GOOD))
    assert approval.capital_cap == 1000
    assert not approval.allow_retrained_weights
    ok = check_approval(
        approval, strategy_version="xs_reversal_long@abc123", model_version=None, today=date(2027, 2, 1)
    )
    assert ok is approval


def test_missing_and_malformed(tmp_path: Path) -> None:
    with pytest.raises(ApprovalError, match="no live approval"):
        load_approval(tmp_path / "nope.yaml")
    with pytest.raises(ApprovalError, match="invalid"):
        load_approval(write(tmp_path, GOOD + "extra_key: 1\n"))
    with pytest.raises(ApprovalError, match="invalid"):
        load_approval(write(tmp_path, "strategy_version: [unclosed\n"))
    with pytest.raises(ApprovalError, match="invalid"):
        load_approval(write(tmp_path, GOOD.replace("capital_cap: 1000", "capital_cap: 0")))


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        (
            {"strategy_version": "xs_reversal_long@abc123", "model_version": None, "today": date(2027, 2, 2)},
            "expired",
        ),
        (
            {"strategy_version": "xs_reversal_long@zzz", "model_version": None, "today": date(2027, 1, 5)},
            "strategy",
        ),
        (
            {"strategy_version": "xs_reversal_long@abc123", "model_version": "m1", "today": date(2027, 1, 5)},
            "model",
        ),
    ],
)
def test_check_refuses(tmp_path: Path, kwargs: dict[str, object], message: str) -> None:
    approval = load_approval(write(tmp_path, GOOD))
    with pytest.raises(ApprovalError, match=message):
        check_approval(approval, **kwargs)  # type: ignore[arg-type]
