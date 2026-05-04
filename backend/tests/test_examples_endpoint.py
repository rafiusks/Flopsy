"""Tests for the /api/models/examples endpoint."""

import json
import time
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def temp_cache(tmp_path, monkeypatch):
    d = tmp_path / "example_urls"
    monkeypatch.setattr("flopsy.api.model_routes.EXAMPLES_CACHE_DIR", d)
    yield d


def test_examples_hf_filters_to_images_and_caps_at_six(temp_cache, monkeypatch) -> None:
    from flopsy import server as server_module

    fake_info = MagicMock()
    siblings = []
    for i in range(10):
        s = MagicMock()
        s.rfilename = f"image_{i}.png"
        siblings.append(s)
    # Mix in a non-image
    txt = MagicMock()
    txt.rfilename = "config.json"
    siblings.append(txt)
    fake_info.siblings = siblings

    with TestClient(server_module.app) as client:
        fake_hf = MagicMock()
        fake_hf.api = MagicMock()
        fake_hf.api.model_info = MagicMock(return_value=fake_info)
        monkeypatch.setattr(server_module.app.state.services, "hf_source", fake_hf)

        r = client.get("/api/models/examples", params={"model_id": "user/repo", "source": "huggingface"})

    assert r.status_code == 200
    images = r.json()["images"]
    assert len(images) == 6
    assert all("image_" in img["url"] for img in images)
    assert all(img["url"].startswith("https://huggingface.co/user/repo/resolve/main/") for img in images)


def test_examples_returns_empty_when_no_siblings(temp_cache, monkeypatch) -> None:
    from flopsy import server as server_module

    fake_info = MagicMock()
    fake_info.siblings = []

    with TestClient(server_module.app) as client:
        fake_hf = MagicMock()
        fake_hf.api = MagicMock()
        fake_hf.api.model_info = MagicMock(return_value=fake_info)
        monkeypatch.setattr(server_module.app.state.services, "hf_source", fake_hf)

        r = client.get("/api/models/examples", params={"model_id": "user/repo", "source": "huggingface"})

    assert r.status_code == 200
    assert r.json()["images"] == []


def test_examples_cache_hit(temp_cache, monkeypatch) -> None:
    from flopsy import server as server_module

    temp_cache.mkdir(parents=True, exist_ok=True)
    cached = {
        "images": [{"url": "https://example.com/a.png", "thumbnail_url": None}],
        "fetched_at": time.time(),
    }
    # New cache key shape: safe_model_name (`user--repo`) + source suffix.
    (temp_cache / "user--repo__huggingface.json").write_text(json.dumps(cached))

    # Stub model_info to verify it is NOT called when cached
    called = {"hit": False}
    def boom(*a, **k):
        called["hit"] = True
        raise RuntimeError("should not be called")

    with TestClient(server_module.app) as client:
        fake_hf = MagicMock()
        fake_hf.api = MagicMock()
        fake_hf.api.model_info = boom
        monkeypatch.setattr(server_module.app.state.services, "hf_source", fake_hf)

        r = client.get("/api/models/examples", params={"model_id": "user/repo", "source": "huggingface"})

    assert r.status_code == 200
    assert r.json()["images"][0]["url"] == "https://example.com/a.png"
    assert called["hit"] is False
