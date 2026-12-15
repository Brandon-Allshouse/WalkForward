"""Parameter grids."""

from __future__ import annotations

from walkforward.research.sweep import grid, label


def test_grid() -> None:
    assert grid({"a": 1}, {}) == [{"a": 1}]
    points = grid({"a": 1, "b": 0}, {"b": [1, 2], "c": ["x", "y"]})
    assert points == [
        {"a": 1, "b": 1, "c": "x"},
        {"a": 1, "b": 1, "c": "y"},
        {"a": 1, "b": 2, "c": "x"},
        {"a": 1, "b": 2, "c": "y"},
    ]


def test_label() -> None:
    assert label({"a": 1, "b": 2.5}, ["b", "a"]) == "b=2.5, a=1"
    assert label({"a": 1}, []) == "base"
