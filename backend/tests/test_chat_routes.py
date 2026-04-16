"""Integration tests for chat API routes."""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def mock_llm_server():
    """Create a mock LLMServer."""
    server = MagicMock()
    server.is_running = False
    server.loaded_model = None
    server.api_key = "test-key"
    server.base_url = "http://127.0.0.1:18424"
    server.start = AsyncMock()
    server.stop = AsyncMock()
    server.load_model = AsyncMock()
    server.unload_model = AsyncMock()
    server.get_models = AsyncMock(return_value=[])
    server.check_health = AsyncMock(return_value="ok")
    return server


@pytest.fixture
def client_with_llm(mock_llm_server):
    """TestClient with mock LLM server injected after lifespan runs."""
    from flopsy import server as server_module

    with TestClient(server_module.app, raise_server_exceptions=False) as client:
        # Inject mocks AFTER lifespan — lifespan overwrites these on startup
        server_module.app.state.llm_available = True
        server_module.app.state.llm_server = mock_llm_server
        yield client, mock_llm_server

    # Cleanup so other tests see a clean slate
    server_module.app.state.llm_available = False
    server_module.app.state.llm_server = None


@pytest.fixture
def client_no_llm():
    """TestClient with no LLM server (binary not found)."""
    from flopsy import server as server_module

    with TestClient(server_module.app, raise_server_exceptions=False) as client:
        server_module.app.state.llm_available = False
        server_module.app.state.llm_server = None
        yield client


# ---------------------------------------------------------------------------
# GET /api/chat/status
# ---------------------------------------------------------------------------

def test_chat_status_available(client_with_llm):
    """GET /api/chat/status returns available=True when LLM server exists and running."""
    client, mock_llm = client_with_llm
    mock_llm.is_running = True
    mock_llm.loaded_model = "test-model.gguf"
    mock_llm.check_health = AsyncMock(return_value="ok")

    resp = client.get("/api/chat/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["available"] is True
    assert data["server_running"] is True
    assert data["loaded_model"] == "test-model.gguf"
    assert data["health"] == "ok"


def test_chat_status_unavailable(client_no_llm):
    """GET /api/chat/status returns available=False when no binary."""
    resp = client_no_llm.get("/api/chat/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["available"] is False


def test_chat_status_not_running(client_with_llm):
    """GET /api/chat/status with server not running returns correct fields."""
    client, mock_llm = client_with_llm
    mock_llm.is_running = False

    resp = client.get("/api/chat/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["available"] is True
    assert data["server_running"] is False
    assert data["health"] == "error"


def test_chat_status_health_error_on_exception(client_with_llm):
    """GET /api/chat/status returns health='error' when check_health raises."""
    client, mock_llm = client_with_llm
    mock_llm.is_running = True
    mock_llm.check_health = AsyncMock(side_effect=ConnectionError("unreachable"))

    resp = client.get("/api/chat/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["available"] is True
    assert data["server_running"] is True
    assert data["health"] == "error"


# ---------------------------------------------------------------------------
# POST /api/chat/models/load
# ---------------------------------------------------------------------------

def test_chat_load_model(client_with_llm):
    """POST /api/chat/models/load starts server and loads model."""
    client, mock_llm = client_with_llm
    mock_llm.is_running = False

    resp = client.post("/api/chat/models/load", json={"filename": "llama-3.2-3b.Q4_K_M.gguf"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "loading"
    assert data["model"] == "llama-3.2-3b.Q4_K_M.gguf"

    # Should have started the server since it wasn't running
    mock_llm.start.assert_called_once()
    mock_llm.load_model.assert_called_once_with("llama-3.2-3b.Q4_K_M.gguf")


def test_chat_load_model_already_running(client_with_llm):
    """POST /api/chat/models/load skips start() when server already running."""
    client, mock_llm = client_with_llm
    mock_llm.is_running = True

    resp = client.post("/api/chat/models/load", json={"filename": "mistral.Q4_K_M.gguf"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "loading"

    # Server already running — should NOT call start again
    mock_llm.start.assert_not_called()
    mock_llm.load_model.assert_called_once_with("mistral.Q4_K_M.gguf")


def test_chat_load_model_no_binary(client_no_llm):
    """POST /api/chat/models/load returns 503 when no binary."""
    resp = client_no_llm.post("/api/chat/models/load", json={"filename": "test.gguf"})
    assert resp.status_code == 503


# ---------------------------------------------------------------------------
# POST /api/chat/models/unload
# ---------------------------------------------------------------------------

def test_chat_unload_model(client_with_llm):
    """POST /api/chat/models/unload calls unload_model when server is running."""
    client, mock_llm = client_with_llm
    mock_llm.is_running = True

    resp = client.post("/api/chat/models/unload")
    assert resp.status_code == 200
    mock_llm.unload_model.assert_called_once()


def test_chat_unload_model_not_running(client_with_llm):
    """POST /api/chat/models/unload when server not running is a no-op."""
    client, mock_llm = client_with_llm
    mock_llm.is_running = False

    resp = client.post("/api/chat/models/unload")
    assert resp.status_code == 200
    mock_llm.unload_model.assert_not_called()


def test_chat_unload_model_no_binary(client_no_llm):
    """POST /api/chat/models/unload returns 200 when no binary (no-op)."""
    resp = client_no_llm.post("/api/chat/models/unload")
    assert resp.status_code == 200


# ---------------------------------------------------------------------------
# GET /api/chat/models — filesystem fallback
# ---------------------------------------------------------------------------

def test_chat_models_filesystem_fallback(client_with_llm, tmp_path):
    """GET /api/chat/models falls back to filesystem when server not running."""
    client, mock_llm = client_with_llm
    mock_llm.is_running = False

    # Create fake GGUF files in a temp directory
    fake_gguf = tmp_path / ".flopsy" / "models" / "gguf"
    fake_gguf.mkdir(parents=True)
    (fake_gguf / "model-a.gguf").write_bytes(b"x" * 1000)
    (fake_gguf / "model-b.gguf").write_bytes(b"y" * 2000)

    with patch("flopsy.server.Path.home", return_value=tmp_path):
        resp = client.get("/api/chat/models")

    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    filenames = [m["filename"] for m in data]
    assert "model-a.gguf" in filenames
    assert "model-b.gguf" in filenames
    # All should be unloaded status
    for entry in data:
        assert entry["status"] == "unloaded"
        assert isinstance(entry["size_bytes"], int)


def test_chat_models_empty_when_no_dir(client_with_llm, tmp_path):
    """GET /api/chat/models returns empty list when gguf dir does not exist."""
    client, mock_llm = client_with_llm
    mock_llm.is_running = False

    fake_home = tmp_path / "nonexistent_home"
    # Don't create the directory — it won't exist

    with patch("flopsy.server.Path.home", return_value=fake_home):
        resp = client.get("/api/chat/models")

    assert resp.status_code == 200
    assert resp.json() == []


def test_chat_models_from_server_when_running(client_with_llm):
    """GET /api/chat/models returns server response when server is running."""
    client, mock_llm = client_with_llm
    mock_llm.is_running = True
    server_models = {"data": [{"id": "mistral.gguf", "object": "model"}]}
    mock_llm.get_models = AsyncMock(return_value=server_models)

    resp = client.get("/api/chat/models")
    assert resp.status_code == 200
    data = resp.json()
    assert data == server_models


def test_chat_models_filesystem_fallback_on_server_error(client_with_llm, tmp_path):
    """GET /api/chat/models falls back to filesystem when server.get_models raises."""
    client, mock_llm = client_with_llm
    mock_llm.is_running = True
    mock_llm.get_models = AsyncMock(side_effect=ConnectionError("server down"))

    fake_gguf = tmp_path / ".flopsy" / "models" / "gguf"
    fake_gguf.mkdir(parents=True)
    (fake_gguf / "fallback.gguf").write_bytes(b"z" * 500)

    with patch("flopsy.server.Path.home", return_value=tmp_path):
        resp = client.get("/api/chat/models")

    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["filename"] == "fallback.gguf"
