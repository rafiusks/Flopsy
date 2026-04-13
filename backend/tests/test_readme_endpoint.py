"""Tests for the /api/models/readme endpoint."""

import json
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def temp_cache(tmp_path, monkeypatch):
    cache_dir = tmp_path / "readmes"
    monkeypatch.setattr("flopsy.server.README_CACHE_DIR", cache_dir)
    yield cache_dir


def test_readme_hf_happy_path(temp_cache, monkeypatch) -> None:
    from flopsy import server as server_module

    fake_info = MagicMock()
    fake_info.card_data = None  # force the raw fetch path

    class FakeResp:
        status = 200
        async def text(self):
            return "# My Model\n\nDescription."
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False

    class FakeSession:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        def get(self, *a, **k):
            return FakeResp()

    with patch("aiohttp.ClientSession", return_value=FakeSession()):
        with TestClient(server_module.app) as client:
            # Stub HF source AFTER lifespan reinitializes it
            fake_hf = MagicMock()
            fake_hf.api = MagicMock()
            fake_hf.api.model_info = MagicMock(return_value=fake_info)
            monkeypatch.setattr(server_module, "hf_source", fake_hf)

            r = client.get("/api/models/readme", params={"model_id": "user/repo", "source": "huggingface"})

    assert r.status_code == 200
    data = r.json()
    assert "My Model" in data["readme"]
    assert data["cached"] is False
    assert data["source"] == "huggingface"


def test_readme_404_returns_null(temp_cache, monkeypatch) -> None:
    from flopsy import server as server_module

    class FakeResp:
        status = 404
        async def text(self):
            return ""
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False

    class FakeSession:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        def get(self, *a, **k):
            return FakeResp()

    with patch("aiohttp.ClientSession", return_value=FakeSession()):
        with TestClient(server_module.app) as client:
            fake_hf = MagicMock()
            fake_hf.api = MagicMock()
            fake_hf.api.model_info = MagicMock(side_effect=Exception("not found"))
            monkeypatch.setattr(server_module, "hf_source", fake_hf)

            r = client.get("/api/models/readme", params={"model_id": "user/missing", "source": "huggingface"})

    assert r.status_code == 200
    assert r.json()["readme"] is None


def test_readme_cache_hit(temp_cache, monkeypatch) -> None:
    from flopsy import server as server_module

    temp_cache.mkdir(parents=True, exist_ok=True)
    cache_path = temp_cache / "user__repo.md"
    cache_meta = temp_cache / "user__repo.meta.json"
    cache_path.write_text("# Cached")
    cache_meta.write_text(json.dumps({"source": "huggingface", "fetched_at": time.time()}))

    with TestClient(server_module.app) as client:
        r = client.get("/api/models/readme", params={"model_id": "user/repo", "source": "huggingface"})

    assert r.status_code == 200
    data = r.json()
    assert data["cached"] is True
    assert "Cached" in data["readme"]


def test_readme_cache_expired_refetches(temp_cache, monkeypatch) -> None:
    from flopsy import server as server_module

    temp_cache.mkdir(parents=True, exist_ok=True)
    cache_path = temp_cache / "user__repo.md"
    cache_meta = temp_cache / "user__repo.meta.json"
    cache_path.write_text("# Old")
    # 8 days ago — past the 7-day TTL
    cache_meta.write_text(json.dumps({"source": "huggingface", "fetched_at": time.time() - 8 * 86400}))

    class FakeResp:
        status = 200
        async def text(self):
            return "# Fresh"
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False

    class FakeSession:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        def get(self, *a, **k):
            return FakeResp()

    with patch("aiohttp.ClientSession", return_value=FakeSession()):
        with TestClient(server_module.app) as client:
            fake_hf = MagicMock()
            fake_hf.api = MagicMock()
            fake_hf.api.model_info = MagicMock(side_effect=Exception("force raw"))
            monkeypatch.setattr(server_module, "hf_source", fake_hf)

            r = client.get("/api/models/readme", params={"model_id": "user/repo", "source": "huggingface"})

    assert "Fresh" in r.json()["readme"]
