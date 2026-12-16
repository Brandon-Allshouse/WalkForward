"""The live-trading approval file, `live_approval.yaml` (SPEC §12.1), read-only here.

The approval is the second of the two keys for live trading. It names the exact strategy
version, model version, capital cap and expiry date. Only `wf live approve` (milestone 10,
interactive, human only) writes it; this module only reads and checks it, so nothing in the
codebase can create an approval programmatically.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

APPROVAL_FILE = Path("live_approval.yaml")


class ApprovalError(RuntimeError):
    """The approval is missing, malformed, expired or doesn't match what is about to run."""


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    strategy_version: str = Field(min_length=1)
    model_version: str | None = None
    capital_cap: float = Field(gt=0)
    expires: date
    approved_by: str = Field(min_length=1)
    approved_at: datetime
    allow_retrained_weights: bool = False


def load_approval(path: Path = APPROVAL_FILE) -> Approval:
    """Parse and validate an approval file (no expiry or version check: see `check_approval`)."""
    if not path.exists():
        raise ApprovalError(f"no live approval at {path}: run `wf live approve` (human only)")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return Approval.model_validate(data)
    except (yaml.YAMLError, ValueError) as exc:  # pydantic.ValidationError is a ValueError
        raise ApprovalError(f"invalid live approval {path}: {exc}") from exc


def check_approval(
    approval: Approval, *, strategy_version: str, model_version: str | None, today: date
) -> Approval:
    """Refuse an expired approval or one for a different strategy or model version."""
    if today > approval.expires:
        raise ApprovalError(f"live approval expired on {approval.expires}")
    if approval.strategy_version != strategy_version:
        raise ApprovalError(
            f"live approval is for strategy {approval.strategy_version}, not {strategy_version}"
        )
    if approval.model_version != model_version:
        raise ApprovalError(f"live approval is for model {approval.model_version}, not {model_version}")
    return approval
