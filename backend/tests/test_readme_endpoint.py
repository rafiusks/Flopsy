"""Tests for the /api/models/readme endpoint."""

import json
import time
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def temp_cache(tmp_path, monkeypatch):
    cache_dir = tmp_path / "readmes"
    monkeypatch.setattr("flopsy.api.model_routes.README_CACHE_DIR", cache_dir)
    yield cache_dir


class _FakeContent:
    def __init__(self, body: bytes) -> None:
        self._body = body

    async def read(self, _max: int) -> bytes:
        return self._body


class _FakeResp:
    """Mocks aiohttp ClientResponse just enough for _fetch_text_capped."""

    def __init__(self, status: int = 200, body: str = "") -> None:
        self.status = status
        encoded = body.encode("utf-8")
        self.content_length = len(encoded)
        self.content = _FakeContent(encoded)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class _FakeSession:
    def __init__(self, resp: _FakeResp) -> None:
        self._resp = resp

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def get(self, *a, **k):
        return self._resp


def test_readme_hf_happy_path(temp_cache) -> None:
    from flopsy import server as server_module

    body = "# My Model\n\nDescription."
    with patch("aiohttp.ClientSession", return_value=_FakeSession(_FakeResp(200, body))):
        with TestClient(server_module.app) as client:
            r = client.get("/api/models/readme", params={"model_id": "user/repo", "source": "huggingface"})

    assert r.status_code == 200
    data = r.json()
    assert "My Model" in data["readme"]
    assert data["cached"] is False
    assert data["source"] == "huggingface"


def test_readme_hf_strips_model_card_front_matter(temp_cache) -> None:
    from flopsy import server as server_module

    body = "---\nlicense: apache-2.0\ntags:\n  - z-image\n---\n\n# My Model\n\nDescription."
    with patch("aiohttp.ClientSession", return_value=_FakeSession(_FakeResp(200, body))):
        with TestClient(server_module.app) as client:
            r = client.get("/api/models/readme", params={"model_id": "user/repo", "source": "huggingface"})

    assert r.status_code == 200
    data = r.json()
    assert data["readme"].startswith("# My Model")
    assert "license: apache-2.0" not in data["readme"]


def test_readme_cache_hit_strips_model_card_front_matter(temp_cache) -> None:
    from flopsy import server as server_module

    temp_cache.mkdir(parents=True, exist_ok=True)
    cache_path = temp_cache / "user--repo__huggingface.md"
    cache_meta = temp_cache / "user--repo__huggingface.meta.json"
    cache_path.write_text("---\nlicense: mit\n---\n\n# Cached")
    cache_meta.write_text(json.dumps({"source": "huggingface", "fetched_at": time.time()}))

    with TestClient(server_module.app) as client:
        r = client.get("/api/models/readme", params={"model_id": "user/repo", "source": "huggingface"})

    assert r.status_code == 200
    assert r.json()["readme"] == "# Cached"


def test_readme_404_returns_null(temp_cache) -> None:
    from flopsy import server as server_module

    with patch("aiohttp.ClientSession", return_value=_FakeSession(_FakeResp(404, ""))):
        with TestClient(server_module.app) as client:
            r = client.get("/api/models/readme", params={"model_id": "user/missing", "source": "huggingface"})

    assert r.status_code == 200
    assert r.json()["readme"] is None


def test_readme_cache_hit(temp_cache) -> None:
    from flopsy import server as server_module

    temp_cache.mkdir(parents=True, exist_ok=True)
    # New cache key shape: safe_model_name (`user--repo`) + source suffix.
    cache_path = temp_cache / "user--repo__huggingface.md"
    cache_meta = temp_cache / "user--repo__huggingface.meta.json"
    cache_path.write_text("# Cached")
    cache_meta.write_text(json.dumps({"source": "huggingface", "fetched_at": time.time()}))

    with TestClient(server_module.app) as client:
        r = client.get("/api/models/readme", params={"model_id": "user/repo", "source": "huggingface"})

    assert r.status_code == 200
    data = r.json()
    assert data["cached"] is True
    assert "Cached" in data["readme"]


def test_readme_cache_expired_refetches(temp_cache) -> None:
    from flopsy import server as server_module

    temp_cache.mkdir(parents=True, exist_ok=True)
    cache_path = temp_cache / "user--repo__huggingface.md"
    cache_meta = temp_cache / "user--repo__huggingface.meta.json"
    cache_path.write_text("# Old")
    # 8 days ago — past the 7-day TTL
    cache_meta.write_text(json.dumps({"source": "huggingface", "fetched_at": time.time() - 8 * 86400}))

    with patch("aiohttp.ClientSession", return_value=_FakeSession(_FakeResp(200, "# Fresh"))):
        with TestClient(server_module.app) as client:
            r = client.get("/api/models/readme", params={"model_id": "user/repo", "source": "huggingface"})

    assert "Fresh" in r.json()["readme"]


def test_readme_cache_isolated_by_source(temp_cache) -> None:
    """An HF cache entry must NOT be served when the same id is queried as civitai."""
    from flopsy import server as server_module

    temp_cache.mkdir(parents=True, exist_ok=True)
    (temp_cache / "user--repo__huggingface.md").write_text("# HF body")
    (temp_cache / "user--repo__huggingface.meta.json").write_text(
        json.dumps({"source": "huggingface", "fetched_at": time.time()})
    )

    civ_payload = json.dumps({"description": "# Civ body"})
    with patch("aiohttp.ClientSession", return_value=_FakeSession(_FakeResp(200, civ_payload))):
        with TestClient(server_module.app) as client:
            r = client.get("/api/models/readme", params={"model_id": "user/repo", "source": "civitai"})

    data = r.json()
    assert data["readme"] == "# Civ body"
    assert data["cached"] is False
