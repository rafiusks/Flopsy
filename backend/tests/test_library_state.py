"""Tests for library_state module."""

import json
import logging
import time
from pathlib import Path

import pytest


def test_read_last_used_returns_empty_dict_on_missing_file(tmp_path: Path) -> None:
    from flopsy.library_state import read_last_used

    assert read_last_used(tmp_path / "missing.json") == {}


def test_read_last_used_returns_empty_dict_on_corrupt_file(tmp_path: Path, caplog) -> None:
    from flopsy.library_state import read_last_used

    target = tmp_path / "library_state.json"
    target.write_text("{not valid json")

    with caplog.at_level(logging.WARNING, logger="flopsy.library_state"):
        result = read_last_used(target)

    assert result == {}
    assert any("library_state" in r.message.lower() for r in caplog.records)


def test_touch_writes_atomically(tmp_path: Path) -> None:
    from flopsy.library_state import touch, read_last_used

    target = tmp_path / "library_state.json"
    touch("model_a", target)

    siblings = sorted(s.name for s in tmp_path.iterdir())
    assert siblings == ["library_state.json"]
    data = read_last_used(target)
    assert "model_a" in data
    assert isinstance(data["model_a"], float)
    assert abs(data["model_a"] - time.time()) < 5


def test_touch_round_trip_multiple_models(tmp_path: Path) -> None:
    from flopsy.library_state import touch, read_last_used

    target = tmp_path / "library_state.json"
    touch("model_a", target)
    touch("model_b", target)
    touch("model_a", target)

    data = read_last_used(target)
    assert set(data.keys()) == {"model_a", "model_b"}
    assert data["model_a"] >= data["model_b"]


def test_read_last_used_ignores_non_dict_payload(tmp_path: Path, caplog) -> None:
    from flopsy.library_state import read_last_used

    target = tmp_path / "library_state.json"
    target.write_text(json.dumps([1, 2, 3]))

    with caplog.at_level(logging.WARNING, logger="flopsy.library_state"):
        result = read_last_used(target)

    assert result == {}
