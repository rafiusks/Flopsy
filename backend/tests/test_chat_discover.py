"""Tests for /api/chat/discover, /api/chat/system-ram, DELETE /api/chat/models/{filename},
enhanced GET /api/chat/gguf-files, and POST /api/chat/download endpoints."""

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_llm_server():
    server = MagicMock()
    server.is_running = False
    server.loaded_model = None
    server.api_key = "test-key"
    server.start = AsyncMock()
    server.stop = AsyncMock()
    server.load_model = AsyncMock()
    server.unload_model = AsyncMock()
    return server


@pytest.fixture
def client_with_llm(mock_llm_server):
    from flopsy import server as server_module

    with TestClient(server_module.app, raise_server_exceptions=False) as client:
        server_module.app.state.llm_available = True
        server_module.app.state.llm_server = mock_llm_server
        yield client, mock_llm_server

    server_module.app.state.llm_available = False
    server_module.app.state.llm_server = None


@pytest.fixture
def client():
    from flopsy import server as server_module

    with TestClient(server_module.app, raise_server_exceptions=False) as c:
        server_module.app.state.llm_available = False
        server_module.app.state.llm_server = None
        yield c


# ---------------------------------------------------------------------------
# Helper: build a fake HF ModelInfo stub
# ---------------------------------------------------------------------------

def _make_hf_model(
    model_id="org/model-Q4_K_M",
    author="org",
    downloads=1000,
    likes=50,
    tags=None,
    pipeline_tag="text-generation",
):
    m = MagicMock()
    m.id = model_id
    m.author = author
    m.downloads = downloads
    m.likes = likes
    m.tags = tags or ["gguf"]
    m.pipeline_tag = pipeline_tag
    m.lastModified = None
    return m


# ---------------------------------------------------------------------------
# GET /api/chat/discover
# ---------------------------------------------------------------------------

def test_discover_no_query_returns_list(client):
    """GET /api/chat/discover with no query returns a list of models."""

    fake_models = [_make_hf_model("org/model-a"), _make_hf_model("org/model-b")]

    with patch("flopsy.api.chat_routes._trending_cache", {"data": None, "expires": 0}):
        with patch("huggingface_hub.HfApi") as MockApi:
            MockApi.return_value.list_models.return_value = iter(fake_models)
            resp = client.get("/api/chat/discover")

    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list)
    assert len(data) == 2
    assert data[0]["id"] == "org/model-a"
    assert data[0]["downloads"] == 1000


def test_discover_with_query_passes_search(client):
    """GET /api/chat/discover?q=llama passes search param to HfApi."""

    fake_models = [_make_hf_model("meta/llama-3")]

    with patch("huggingface_hub.HfApi") as MockApi:
        mock_api = MockApi.return_value
        mock_api.list_models.return_value = iter(fake_models)
        resp = client.get("/api/chat/discover?q=llama")

    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["id"] == "meta/llama-3"
    # Verify search was passed
    call_kwargs = mock_api.list_models.call_args.kwargs
    assert call_kwargs.get("search") == "llama"


def test_discover_hf_error_returns_502(client):
    """GET /api/chat/discover returns 502 when HfApi raises."""
    with patch("flopsy.api.chat_routes._trending_cache", {"data": None, "expires": 0}):
        with patch("huggingface_hub.HfApi") as MockApi:
            MockApi.return_value.list_models.side_effect = RuntimeError("HF down")
            resp = client.get("/api/chat/discover")

    assert resp.status_code == 502
    assert "HuggingFace" in resp.json()["detail"]


def test_discover_trending_cache_used(client):
    """GET /api/chat/discover (no query) uses cache when not expired."""
    from flopsy.api import chat_routes

    cached_data = [{"id": "cached/model", "author": "x", "downloads": 5, "likes": 0,
                    "tags": [], "pipeline_tag": None, "last_modified": None}]
    future_expires = time.time() + 600

    with patch.object(chat_routes, "_trending_cache", {"data": cached_data, "expires": future_expires}):
        with patch("huggingface_hub.HfApi") as MockApi:
            resp = client.get("/api/chat/discover")
            MockApi.assert_not_called()

    assert resp.status_code == 200
    data = resp.json()
    assert data[0]["id"] == "cached/model"


def test_discover_trending_cache_refreshed_when_expired(client):
    """GET /api/chat/discover (no query) fetches fresh data when cache is expired."""
    from flopsy.api import chat_routes

    fresh_model = _make_hf_model("fresh/model")
    with patch.object(chat_routes, "_trending_cache", {"data": None, "expires": 0}):
        with patch("huggingface_hub.HfApi") as MockApi:
            MockApi.return_value.list_models.return_value = iter([fresh_model])
            resp = client.get("/api/chat/discover")
            MockApi.assert_called_once()

    assert resp.status_code == 200
    data = resp.json()
    assert data[0]["id"] == "fresh/model"


# ---------------------------------------------------------------------------
# GET /api/chat/system-ram
# ---------------------------------------------------------------------------

def test_system_ram_returns_ints(client):
    """GET /api/chat/system-ram returns integer MB values."""
    resp = client.get("/api/chat/system-ram")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data["total_ram_mb"], int)
    assert isinstance(data["available_ram_mb"], int)
    assert data["total_ram_mb"] > 0
    assert data["available_ram_mb"] > 0
    assert data["available_ram_mb"] <= data["total_ram_mb"]


def test_system_ram_uses_psutil(client):
    """GET /api/chat/system-ram reads psutil.virtual_memory()."""
    from flopsy.api import chat_routes

    fake_vm = MagicMock()
    fake_vm.total = 16 * 1024 * 1024 * 1024  # 16 GB
    fake_vm.available = 8 * 1024 * 1024 * 1024  # 8 GB

    with patch.object(chat_routes.psutil, "virtual_memory", return_value=fake_vm):
        resp = client.get("/api/chat/system-ram")

    assert resp.status_code == 200
    data = resp.json()
    assert data["total_ram_mb"] == 16 * 1024
    assert data["available_ram_mb"] == 8 * 1024


# ---------------------------------------------------------------------------
# DELETE /api/chat/models/{filename}
# ---------------------------------------------------------------------------

def test_delete_model_invalid_filename(client):
    """DELETE /api/chat/models/{filename} returns 400 for filename with invalid chars."""
    # Dollar sign is not in [a-zA-Z0-9._-] and survives routing (URL-encoded %24)
    resp = client.delete("/api/chat/models/bad%24file.gguf")
    assert resp.status_code == 400


def test_delete_model_invalid_filename_slash(client):
    """DELETE /api/chat/models/{filename} returns 400 for filename with spaces."""
    # Space (encoded as %20) is not in [a-zA-Z0-9._-]
    resp = client.delete("/api/chat/models/bad%20file.gguf")
    assert resp.status_code == 400


def test_delete_model_not_found(client, tmp_path):
    """DELETE /api/chat/models/{filename} returns 404 when file doesn't exist."""
    gguf_dir = tmp_path / "gguf"
    gguf_dir.mkdir()

    with patch("flopsy.api.chat_routes.Path") as MockPath:
        # Make Path.home() / ... / filename resolve to a non-existent file
        mock_target = MagicMock()
        mock_target.exists.return_value = False
        MockPath.home.return_value.__truediv__.return_value.__truediv__.return_value.__truediv__.return_value.__truediv__.return_value = mock_target

        with patch("pathlib.Path.home", return_value=tmp_path):
            resp = client.delete("/api/chat/models/nonexistent.gguf")

    assert resp.status_code == 404


def test_delete_model_success(client_with_llm, tmp_path):
    """DELETE /api/chat/models/{filename} deletes the file and returns status."""
    client, mock_llm = client_with_llm
    mock_llm.is_running = False

    gguf_dir = tmp_path / ".flopsy" / "models" / "gguf"
    gguf_dir.mkdir(parents=True)
    model_file = gguf_dir / "test-model.Q4_K_M.gguf"
    model_file.write_text("fake gguf content")

    with patch("pathlib.Path.home", return_value=tmp_path):
        resp = client.delete("/api/chat/models/test-model.Q4_K_M.gguf")

    assert resp.status_code == 200
    assert resp.json()["status"] == "deleted"
    assert not model_file.exists()


def test_delete_model_unloads_if_loaded(client_with_llm, tmp_path):
    """DELETE /api/chat/models/{filename} unloads model from llama-server if loaded."""
    client, mock_llm = client_with_llm
    mock_llm.is_running = True
    mock_llm.loaded_model = "loaded-model.Q4_K_M.gguf"

    gguf_dir = tmp_path / ".flopsy" / "models" / "gguf"
    gguf_dir.mkdir(parents=True)
    model_file = gguf_dir / "loaded-model.Q4_K_M.gguf"
    model_file.write_text("fake gguf content")

    with patch("pathlib.Path.home", return_value=tmp_path):
        resp = client.delete("/api/chat/models/loaded-model.Q4_K_M.gguf")

    assert resp.status_code == 200
    mock_llm.unload_model.assert_called_once()


def test_delete_model_no_unload_if_different_model_loaded(client_with_llm, tmp_path):
    """DELETE /api/chat/models/{filename} does NOT unload when a different model is loaded."""
    client, mock_llm = client_with_llm
    mock_llm.is_running = True
    mock_llm.loaded_model = "other-model.Q4_K_M.gguf"

    gguf_dir = tmp_path / ".flopsy" / "models" / "gguf"
    gguf_dir.mkdir(parents=True)
    model_file = gguf_dir / "target-model.Q4_K_M.gguf"
    model_file.write_text("fake gguf content")

    with patch("pathlib.Path.home", return_value=tmp_path):
        resp = client.delete("/api/chat/models/target-model.Q4_K_M.gguf")

    assert resp.status_code == 200
    mock_llm.unload_model.assert_not_called()


# ---------------------------------------------------------------------------
# GET /api/chat/gguf-files (enhanced)
# ---------------------------------------------------------------------------

def _make_tree_item(rfilename, size):
    item = MagicMock()
    item.rfilename = rfilename
    item.size = size
    return item


def test_gguf_files_returns_dict_with_files_key(client):
    """GET /api/chat/gguf-files returns {files: [...]} shape."""
    tree_items = [
        _make_tree_item("model.Q4_K_M.gguf", 4 * 1024 * 1024 * 1024),  # 4GB
        _make_tree_item("model.Q8_0.gguf", 8 * 1024 * 1024 * 1024),    # 8GB
    ]

    with patch("huggingface_hub.list_repo_tree", return_value=iter(tree_items)):
        resp = client.get("/api/chat/gguf-files?model_id=org/model")

    assert resp.status_code == 200
    data = resp.json()
    assert "files" in data
    assert isinstance(data["files"], list)
    assert len(data["files"]) == 2


def test_gguf_files_has_required_fields(client):
    """GET /api/chat/gguf-files each entry has filename, size_bytes, ram_estimate_mb, status."""
    tree_items = [
        _make_tree_item("model.Q4_K_M.gguf", 2 * 1024 * 1024 * 1024),  # 2GB
    ]

    with patch("huggingface_hub.list_repo_tree", return_value=iter(tree_items)):
        resp = client.get("/api/chat/gguf-files?model_id=org/model")

    assert resp.status_code == 200
    entry = resp.json()["files"][0]
    assert "filename" in entry
    assert "size_bytes" in entry
    assert "ram_estimate_mb" in entry
    assert "status" in entry


def test_gguf_files_status_downloaded_when_local(client, tmp_path):
    """GET /api/chat/gguf-files marks file as 'downloaded' when local file exists."""
    gguf_dir = tmp_path / ".flopsy" / "models" / "gguf"
    gguf_dir.mkdir(parents=True)
    (gguf_dir / "model.Q4_K_M.gguf").write_text("fake")

    tree_items = [
        _make_tree_item("model.Q4_K_M.gguf", 2 * 1024 * 1024 * 1024),
    ]

    with patch("huggingface_hub.list_repo_tree", return_value=iter(tree_items)):
        with patch("pathlib.Path.home", return_value=tmp_path):
            resp = client.get("/api/chat/gguf-files?model_id=org/model")

    assert resp.status_code == 200
    entry = resp.json()["files"][0]
    assert entry["status"] == "downloaded"


def test_gguf_files_status_recommended_for_q4km_that_fits(client, tmp_path):
    """GET /api/chat/gguf-files marks Q4_K_M as 'recommended' when it fits with headroom."""
    gguf_dir = tmp_path / ".flopsy" / "models" / "gguf"
    gguf_dir.mkdir(parents=True)

    # 2GB file — should fit on any system with >6GB available
    tree_items = [
        _make_tree_item("model.Q4_K_M.gguf", 2 * 1024 * 1024 * 1024),
    ]

    from flopsy.api import chat_routes
    fake_vm = MagicMock()
    fake_vm.total = 32 * 1024 * 1024 * 1024
    fake_vm.available = 24 * 1024 * 1024 * 1024  # 24 GB available

    with patch.object(chat_routes.psutil, "virtual_memory", return_value=fake_vm):
        with patch("huggingface_hub.list_repo_tree", return_value=iter(tree_items)):
            with patch("pathlib.Path.home", return_value=tmp_path):
                resp = client.get("/api/chat/gguf-files?model_id=org/model")

    assert resp.status_code == 200
    entry = resp.json()["files"][0]
    assert entry["status"] == "recommended"


def test_gguf_files_status_too_large_when_not_enough_ram(client, tmp_path):
    """GET /api/chat/gguf-files marks file as 'too_large' when it exceeds available RAM."""
    gguf_dir = tmp_path / ".flopsy" / "models" / "gguf"
    gguf_dir.mkdir(parents=True)

    # 70GB file — won't fit on a typical system
    tree_items = [
        _make_tree_item("model.Q8_0.gguf", 70 * 1024 * 1024 * 1024),
    ]

    from flopsy.api import chat_routes
    fake_vm = MagicMock()
    fake_vm.total = 16 * 1024 * 1024 * 1024
    fake_vm.available = 8 * 1024 * 1024 * 1024  # 8 GB available

    with patch.object(chat_routes.psutil, "virtual_memory", return_value=fake_vm):
        with patch("huggingface_hub.list_repo_tree", return_value=iter(tree_items)):
            with patch("pathlib.Path.home", return_value=tmp_path):
                resp = client.get("/api/chat/gguf-files?model_id=org/model")

    assert resp.status_code == 200
    entry = resp.json()["files"][0]
    assert entry["status"] == "too_large"


def test_gguf_files_ram_estimate_mb_correct(client, tmp_path):
    """GET /api/chat/gguf-files ram_estimate_mb is size_bytes * 1.2 / 1024 / 1024 rounded."""
    gguf_dir = tmp_path / ".flopsy" / "models" / "gguf"
    gguf_dir.mkdir(parents=True)

    size_bytes = 4_000_000_000  # ~4GB
    expected_mb = round(size_bytes * 1.2 / 1024 / 1024)

    tree_items = [_make_tree_item("model.Q4_K_M.gguf", size_bytes)]

    with patch("huggingface_hub.list_repo_tree", return_value=iter(tree_items)):
        with patch("pathlib.Path.home", return_value=tmp_path):
            resp = client.get("/api/chat/gguf-files?model_id=org/model")

    assert resp.status_code == 200
    entry = resp.json()["files"][0]
    assert entry["ram_estimate_mb"] == expected_mb


# ---------------------------------------------------------------------------
# POST /api/chat/download — progress tracking + cancel + concurrency
# ---------------------------------------------------------------------------

def test_download_exists_returns_early(client, tmp_path):
    """POST /api/chat/download returns status=exists when file already on disk."""
    gguf_dir = tmp_path / ".flopsy" / "models" / "gguf"
    gguf_dir.mkdir(parents=True)
    (gguf_dir / "model.Q4_K_M.gguf").write_text("fake")

    with patch("pathlib.Path.home", return_value=tmp_path):
        resp = client.post("/api/chat/download", json={
            "repo_id": "org/model",
            "filename": "model.Q4_K_M.gguf",
        })

    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "exists"
    assert data["filename"] == "model.Q4_K_M.gguf"
    assert "download_id" in data


def test_download_creates_task_in_active_downloads(client, tmp_path):
    """POST /api/chat/download registers a DownloadTask in download_mgr.active_downloads."""
    from flopsy import server as server_module
    download_mgr = server_module.app.state.services.download_mgr

    gguf_dir = tmp_path / ".flopsy" / "models" / "gguf"
    gguf_dir.mkdir(parents=True)

    # _do_gguf_download runs as a background task — mock it to avoid real download
    with patch("pathlib.Path.home", return_value=tmp_path):
        with patch("flopsy.api.chat_routes._do_gguf_download", new_callable=AsyncMock):
            resp = client.post("/api/chat/download", json={
                "repo_id": "org/model",
                "filename": "model.Q4_K_M.gguf",
            })

    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "queued"
    assert "download_id" in data

    key = "gguf:model.Q4_K_M.gguf"
    assert key in download_mgr.active_downloads
    task = download_mgr.active_downloads[key]
    assert task.model_id == data["download_id"]
    assert task.model_name == "model.Q4_K_M.gguf"
    assert task.current_file == "model.Q4_K_M.gguf"

    # Cleanup
    download_mgr.active_downloads.pop(key, None)


def test_download_cancel_sets_flag(client, tmp_path):
    """DELETE /api/chat/download/{id} sets _cancel on the matching task."""
    from flopsy import server as server_module
    from flopsy.sources import DownloadTask, DownloadStatus, ModelSource
    download_mgr = server_module.app.state.services.download_mgr

    download_id = "test-cancel-id"
    task = DownloadTask(
        model_id=download_id,
        model_name="model.Q4_K_M.gguf",
        source=ModelSource.HUGGINGFACE,
        status=DownloadStatus.DOWNLOADING,
        current_file="model.Q4_K_M.gguf",
    )
    key = "gguf:model.Q4_K_M.gguf"
    download_mgr.active_downloads[key] = task

    resp = client.delete(f"/api/chat/download/{download_id}")
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelling"
    assert task._cancel is True

    # Cleanup
    download_mgr.active_downloads.pop(key, None)


def test_download_cancel_not_found(client):
    """DELETE /api/chat/download/{id} returns 404 for unknown id."""
    resp = client.delete("/api/chat/download/nonexistent-id")
    assert resp.status_code == 404


def test_progress_tqdm_updates_task_fields():
    """_GGUFProgressTqdm.update() writes progress/downloaded_mb/total_mb to the task."""
    from flopsy.api.chat_routes import _GGUFProgressTqdm
    from flopsy.sources import DownloadTask, ModelSource

    task = DownloadTask(
        model_id="test",
        model_name="model.gguf",
        source=ModelSource.HUGGINGFACE,
    )

    tqdm = _GGUFProgressTqdm(total=100 * 1024 * 1024)  # 100 MB total
    tqdm.task = task

    tqdm.update(50 * 1024 * 1024)  # 50 MB chunk
    assert task.downloaded_mb == pytest.approx(50.0, abs=0.2)
    assert task.total_mb == pytest.approx(100.0, abs=0.2)
    assert task.progress == pytest.approx(0.5, abs=0.01)

    tqdm.update(50 * 1024 * 1024)  # another 50 MB
    assert task.progress == pytest.approx(1.0, abs=0.01)


def test_progress_tqdm_raises_on_cancel():
    """_GGUFProgressTqdm.update() raises DownloadCancelled when task._cancel is set."""
    from flopsy.api.chat_routes import _GGUFProgressTqdm, DownloadCancelled
    from flopsy.sources import DownloadTask, ModelSource

    task = DownloadTask(
        model_id="test",
        model_name="model.gguf",
        source=ModelSource.HUGGINGFACE,
    )
    task._cancel = True

    tqdm = _GGUFProgressTqdm(total=1024)
    tqdm.task = task

    with pytest.raises(DownloadCancelled):
        tqdm.update(512)


def test_progress_tqdm_no_total():
    """_GGUFProgressTqdm handles None total gracefully (unknown file size)."""
    from flopsy.api.chat_routes import _GGUFProgressTqdm
    from flopsy.sources import DownloadTask, ModelSource

    task = DownloadTask(
        model_id="test",
        model_name="model.gguf",
        source=ModelSource.HUGGINGFACE,
    )

    tqdm = _GGUFProgressTqdm()  # no total kwarg
    tqdm.task = task

    tqdm.update(1024 * 1024)  # 1 MB
    assert task.downloaded_mb == pytest.approx(1.0, abs=0.1)
    assert task.progress == 0.0  # no total, so progress stays 0
    assert task.total_mb == 0.0


def test_download_duplicate_returns_existing(client, tmp_path):
    """POST /api/chat/download for an already-downloading file returns existing task info."""
    from flopsy import server as server_module
    from flopsy.sources import DownloadTask, DownloadStatus, ModelSource
    download_mgr = server_module.app.state.services.download_mgr

    gguf_dir = tmp_path / ".flopsy" / "models" / "gguf"
    gguf_dir.mkdir(parents=True)

    existing_id = "existing-download-id"
    task = DownloadTask(
        model_id=existing_id,
        model_name="model.Q4_K_M.gguf",
        source=ModelSource.HUGGINGFACE,
        status=DownloadStatus.DOWNLOADING,
        current_file="model.Q4_K_M.gguf",
    )
    key = "gguf:model.Q4_K_M.gguf"
    download_mgr.active_downloads[key] = task

    with patch("pathlib.Path.home", return_value=tmp_path):
        resp = client.post("/api/chat/download", json={
            "repo_id": "org/model",
            "filename": "model.Q4_K_M.gguf",
        })

    assert resp.status_code == 200
    data = resp.json()
    assert data["download_id"] == existing_id
    assert data["status"] == "downloading"

    # Cleanup
    download_mgr.active_downloads.pop(key, None)
