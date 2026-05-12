"""Tests for the /api/sources/discover endpoint."""

import time
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def fresh_cache():
    """Reset the discover cache between tests."""
    from flopsy.api import model_routes
    model_routes._discover_cache.clear()
    yield
    model_routes._discover_cache.clear()


def _stub_sources(monkeypatch, hf_models=None, civitai_models=None, civitai_raises=None):
    """Stub hf_source and civitai_source on the app services container.

    NOTE: must be called AFTER `TestClient(app).__enter__()` runs the lifespan,
    because lifespan re-assigns those globals to fresh source instances.
    """
    from flopsy import server as server_module

    fake_hf = MagicMock()
    fake_hf.list_popular = MagicMock(return_value=hf_models or [])
    monkeypatch.setattr(server_module.app.state.services, "hf_source", fake_hf)

    fake_civitai = MagicMock()
    if civitai_raises:
        fake_civitai.list_popular = AsyncMock(side_effect=civitai_raises)
    else:
        fake_civitai.list_popular = AsyncMock(return_value=civitai_models or [])
    monkeypatch.setattr(server_module.app.state.services, "civitai_source", fake_civitai)


def test_discover_returns_merged_list(monkeypatch, fresh_cache) -> None:
    from flopsy import server as server_module
    from flopsy.sources import RemoteModel, ModelSource

    hf = [RemoteModel(id="hf/a", name="A", description="", source=ModelSource.HUGGINGFACE)]
    cv = [RemoteModel(id="1", name="C", description="", source=ModelSource.CIVITAI)]

    with TestClient(server_module.app) as client:
        _stub_sources(monkeypatch, hf_models=hf, civitai_models=cv)
        r = client.get("/api/sources/discover")

    assert r.status_code == 200
    data = r.json()
    ids = [m["id"] for m in data["models"]]
    assert "hf/a" in ids
    assert "1" in ids
    assert data["sources_status"]["huggingface"] == "ok"
    assert data["sources_status"]["civitai"] == "ok"


def test_discover_returns_hf_trending_before_featured(monkeypatch, fresh_cache) -> None:
    from flopsy import server as server_module
    from flopsy.sources import RemoteModel, ModelSource

    hf = [RemoteModel(id="hf/trending", name="Trending", description="", source=ModelSource.HUGGINGFACE)]

    with TestClient(server_module.app) as client:
        _stub_sources(monkeypatch, hf_models=hf)
        r = client.get("/api/sources/discover")

    ids = [m["id"] for m in r.json()["models"]]
    assert ids[0] == "hf/trending"
    assert ids.index("hf/trending") < ids.index("runwayml/stable-diffusion-v1-5")


def test_discover_dedupes_featured_against_trending(monkeypatch, fresh_cache) -> None:
    from flopsy import server as server_module
    from flopsy.sources import RemoteModel, ModelSource

    # Featured contains stabilityai/sdxl, HF trending also returns it
    hf = [RemoteModel(id="stabilityai/stable-diffusion-xl-base-1.0", name="SDXL", description="", source=ModelSource.HUGGINGFACE)]

    with TestClient(server_module.app) as client:
        _stub_sources(monkeypatch, hf_models=hf)
        r = client.get("/api/sources/discover")

    ids = [m["id"] for m in r.json()["models"]]
    assert ids.count("stabilityai/stable-diffusion-xl-base-1.0") == 1


def test_discover_partial_failure_reports_status(monkeypatch, fresh_cache) -> None:
    from flopsy import server as server_module
    from flopsy.sources import RemoteModel, ModelSource

    hf = [RemoteModel(id="hf/ok", name="OK", description="", source=ModelSource.HUGGINGFACE)]

    with TestClient(server_module.app) as client:
        _stub_sources(monkeypatch, hf_models=hf, civitai_raises=RuntimeError("civitai down"))
        r = client.get("/api/sources/discover")

    data = r.json()
    assert any(m["id"] == "hf/ok" for m in data["models"])
    assert data["sources_status"]["huggingface"] == "ok"
    assert "down" in data["sources_status"]["civitai"]


def test_discover_uses_cache_within_ttl(monkeypatch, fresh_cache) -> None:
    from flopsy import server as server_module
    from flopsy.sources import RemoteModel, ModelSource

    call_count = {"hf": 0}
    def counting_list_popular(limit=30):
        call_count["hf"] += 1
        return [RemoteModel(id="hf/a", name="A", description="", source=ModelSource.HUGGINGFACE)]

    fake_hf = MagicMock()
    fake_hf.list_popular = counting_list_popular
    fake_civitai = MagicMock()
    fake_civitai.list_popular = AsyncMock(return_value=[])

    with TestClient(server_module.app) as client:
        monkeypatch.setattr(server_module.app.state.services, "hf_source", fake_hf)
        monkeypatch.setattr(server_module.app.state.services, "civitai_source", fake_civitai)
        client.get("/api/sources/discover")
        client.get("/api/sources/discover")

    assert call_count["hf"] == 1  # second call should hit cache


def test_discover_cache_expires(monkeypatch, fresh_cache) -> None:
    from flopsy import server as server_module

    call_count = {"hf": 0}
    def counting_list_popular(limit=30):
        call_count["hf"] += 1
        return []

    fake_hf = MagicMock()
    fake_hf.list_popular = counting_list_popular
    fake_civitai = MagicMock()
    fake_civitai.list_popular = AsyncMock(return_value=[])

    with TestClient(server_module.app) as client:
        monkeypatch.setattr(server_module.app.state.services, "hf_source", fake_hf)
        monkeypatch.setattr(server_module.app.state.services, "civitai_source", fake_civitai)
        client.get("/api/sources/discover")
        # Force expiry
        from flopsy.api import model_routes
        for k in list(model_routes._discover_cache.keys()):
            v = model_routes._discover_cache[k]
            model_routes._discover_cache[k] = (v[0], time.time() - 10000)
        client.get("/api/sources/discover")

    assert call_count["hf"] == 2
