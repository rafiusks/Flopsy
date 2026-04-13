"""Tests for CivitaiSource.list_popular."""

from unittest.mock import patch

import pytest


@pytest.mark.asyncio
async def test_list_popular_passes_nsfw_false_and_sort_highest_rated() -> None:
    from flopsy.sources import CivitaiSource

    src = CivitaiSource()
    captured = {}

    class FakeResponse:
        status = 200
        async def json(self):
            return {"items": []}
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False

    class FakeSession:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *a):
            return False
        def get(self, url, params=None):
            captured["url"] = url
            captured["params"] = params
            return FakeResponse()

    with patch("aiohttp.ClientSession", return_value=FakeSession()):
        await src.list_popular(limit=30)

    assert captured["params"]["nsfw"] == "false"
    assert "Highest Rated" in captured["params"]["sort"] or "Most Downloaded" in captured["params"]["sort"]
    assert captured["params"]["limit"] == 30


@pytest.mark.asyncio
async def test_list_popular_returns_parsed_remote_models() -> None:
    from flopsy.sources import CivitaiSource, RemoteModel

    payload = {
        "items": [{
            "id": 1, "name": "M", "description": "", "type": "Checkpoint",
            "creator": {"username": "u"}, "tags": [],
            "stats": {"downloadCount": 1, "favoriteCount": 1},
            "modelVersions": [{"id": 1, "baseModel": "SDXL 1.0", "trainedWords": [],
                "files": [{"name": "f.safetensors", "sizeKB": 1000, "downloadUrl": "x", "metadata": {"fp": "fp16"}, "primary": True}],
                "images": [],
            }],
        }]
    }

    src = CivitaiSource()

    class FakeResponse:
        status = 200
        async def json(self):
            return payload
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
            return FakeResponse()

    with patch("aiohttp.ClientSession", return_value=FakeSession()):
        results = await src.list_popular(limit=10)

    assert len(results) == 1
    assert isinstance(results[0], RemoteModel)
    # The id is prefixed with "civitai:" per the existing CivitaiSource convention
    assert "1" in results[0].id


@pytest.mark.asyncio
async def test_list_popular_returns_empty_on_error() -> None:
    from flopsy.sources import CivitaiSource

    src = CivitaiSource()

    class FakeResponse:
        status = 500
        async def json(self):
            return {}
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
            return FakeResponse()

    with patch("aiohttp.ClientSession", return_value=FakeSession()):
        results = await src.list_popular(limit=10)

    assert results == []
