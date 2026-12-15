"""Tests for the source interfaces' shared helpers."""

from __future__ import annotations

from walkforward.data.sources.base import ACTION_COLUMNS, ActionKind, empty_actions


def test_empty_actions_schema() -> None:
    df = empty_actions()
    assert tuple(df.columns) == ACTION_COLUMNS
    assert df.empty
    assert df["ratio"].dtype == "float64"


def test_action_kinds() -> None:
    assert {k.value for k in ActionKind} == {"split", "dividend", "spinoff", "other"}
