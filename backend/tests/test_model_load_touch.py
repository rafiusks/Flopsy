"""Verify /api/model/load touches library_state.json on success."""

from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient


def test_load_model_touches_library_state(tmp_path: Path, monkeypatch) -> None:
    state_path = tmp_path / "library_state.json"
    monkeypatch.setattr("flopsy.library_state.DEFAULT_PATH", state_path)

    from flopsy import server as server_module

    with TestClient(server_module.app) as client:
        # Stub engine.load_model AFTER lifespan has built the real engine
        # (lifespan reassigns the module-level `engine` global on startup).
        monkeypatch.setattr(
            server_module.engine, "load_model", MagicMock(return_value=None)
        )

        r = client.post("/api/model/load", params={"model_id": "test/model"})

    assert r.status_code == 200
    from flopsy.library_state import read_last_used

    data = read_last_used(state_path)
    assert "test/model" in data


def test_load_model_does_not_touch_on_failure(tmp_path: Path, monkeypatch) -> None:
    state_path = tmp_path / "library_state.json"
    monkeypatch.setattr("flopsy.library_state.DEFAULT_PATH", state_path)

    from flopsy import server as server_module

    with TestClient(server_module.app) as client:
        monkeypatch.setattr(
            server_module.engine,
            "load_model",
            MagicMock(side_effect=RuntimeError("boom")),
        )

        r = client.post("/api/model/load", params={"model_id": "test/model"})

    assert r.status_code == 500
    from flopsy.library_state import read_last_used

    assert read_last_used(state_path) == {}


def test_load_model_returns_200_when_touch_fails(tmp_path: Path, monkeypatch) -> None:
    """Filesystem hiccup in library_state.touch must not fail the request."""
    state_path = tmp_path / "library_state.json"
    monkeypatch.setattr("flopsy.library_state.DEFAULT_PATH", state_path)

    from flopsy import server as server_module

    # Force library_state.touch to raise
    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("flopsy.library_state.touch", boom)

    with TestClient(server_module.app) as client:
        # Stub engine.load_model AFTER lifespan has built the real engine
        # (lifespan reassigns the module-level `engine` global on startup).
        monkeypatch.setattr(
            server_module.engine, "load_model", MagicMock(return_value=None)
        )

        r = client.post("/api/model/load", params={"model_id": "test/model"})

    # Route must still return 200 even though touch failed.
    assert r.status_code == 200
    assert r.json()["status"] == "loaded"
