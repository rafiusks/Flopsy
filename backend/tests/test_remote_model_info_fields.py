"""Tests for the extended RemoteModel metadata fields."""

from unittest.mock import MagicMock, patch


def test_remote_model_default_field_values() -> None:
    from flopsy.sources import RemoteModel, ModelSource

    m = RemoteModel(
        id="x/y", name="X Y", description="", source=ModelSource.HUGGINGFACE
    )
    assert m.license is None
    assert m.trigger_words == []
    assert m.model_type == "checkpoint"
    assert m.format is None
    assert m.base_model is None


def test_hf_source_populates_license_from_card_data() -> None:
    from flopsy.sources import HuggingFaceSource

    fake_model = MagicMock()
    fake_model.id = "stabilityai/stable-diffusion-xl-base-1.0"
    fake_model.tags = ["stable-diffusion-xl"]
    fake_model.likes = 100
    fake_model.downloads = 1000
    fake_model.siblings = []
    fake_model.card_data = MagicMock()
    fake_model.card_data.license = "apache-2.0"

    src = HuggingFaceSource()
    with patch.object(src.api, "list_models", return_value=[fake_model]):
        results = src.search("sdxl", limit=1)

    assert len(results) == 1
    assert results[0].license == "apache-2.0"
    assert results[0].trigger_words == []
    assert results[0].model_type == "checkpoint"


def test_hf_search_accepts_trending_sort() -> None:
    from flopsy.sources import HuggingFaceSource

    fake_model = MagicMock()
    fake_model.id = "org/trending-model"
    fake_model.tags = ["text-to-image"]
    fake_model.likes = 10
    fake_model.downloads = 100
    fake_model.siblings = []
    fake_model.card_data = None

    src = HuggingFaceSource()
    with patch.object(src.api, "list_models", return_value=[fake_model]) as mocked:
        results = src.search("sdxl", limit=5, sort="trending")

    assert results[0].id == "org/trending-model"
    assert mocked.call_args.kwargs["sort"] == "trendingScore"


def test_hf_source_infers_z_image_metadata_from_tags() -> None:
    from flopsy.sources import HuggingFaceSource

    fake_model = MagicMock()
    fake_model.id = "SeeSee21/Z-Anime"
    fake_model.tags = [
        "text-to-image",
        "safetensors",
        "gguf",
        "z-image",
        "license:apache-2.0",
        "base_model:Tongyi-MAI/Z-Image",
        "base_model:finetune:Tongyi-MAI/Z-Image",
    ]
    fake_model.likes = 304
    fake_model.downloads = 9477
    fake_model.siblings = []
    fake_model.card_data = None

    src = HuggingFaceSource()
    with patch.object(src.api, "list_models", return_value=[fake_model]):
        results = src.list_popular(limit=1)

    assert len(results) == 1
    model = results[0]
    assert model.arch == "z-image"
    assert model.license == "apache-2.0"
    assert model.base_model == "Tongyi-MAI/Z-Image"
    assert model.description == "Architecture: z-image"
    assert model.format == "multiple"


def test_civitai_source_maps_trained_words_and_base_model() -> None:
    from flopsy.sources import CivitaiSource

    raw_payload = {
        "items": [
            {
                "id": 12345,
                "name": "TestModel",
                "description": "desc",
                "type": "Checkpoint",
                "creator": {"username": "alice"},
                "tags": [],
                "stats": {"downloadCount": 100, "favoriteCount": 10},
                "modelVersions": [
                    {
                        "id": 1,
                        "baseModel": "SDXL 1.0",
                        "trainedWords": ["alpha", "beta"],
                        "files": [
                            {
                                "name": "model.safetensors",
                                "sizeKB": 6500000,
                                "downloadUrl": "https://civitai.com/api/download/models/1",
                                "metadata": {"fp": "fp16", "format": "SafeTensor"},
                                "primary": True,
                            }
                        ],
                        "images": [{"url": "https://example.com/img.jpg"}],
                    }
                ],
            }
        ]
    }
    src = CivitaiSource()
    results = src._parse_response(raw_payload)

    assert len(results) == 1
    m = results[0]
    assert m.trigger_words == ["alpha", "beta"]
    assert m.base_model == "SDXL 1.0"
    assert m.format == "fp16"


def test_remote_model_response_passthrough_in_server() -> None:
    from flopsy import server
    from flopsy.server import _model_to_response
    from flopsy.sources import RemoteModel, ModelSource

    m = RemoteModel(
        id="x/y",
        name="X",
        description="d",
        source=ModelSource.HUGGINGFACE,
        license="mit",
        trigger_words=["foo"],
        model_type="lora",
        format="fp16",
        base_model="SDXL 1.0",
    )
    fake_dm = MagicMock()
    fake_dm.is_downloaded.return_value = False
    with patch.object(server, "download_mgr", fake_dm):
        resp = _model_to_response(m)
    assert resp.license == "mit"
    assert resp.trigger_words == ["foo"]
    assert resp.model_type == "lora"
    assert resp.format == "fp16"
    assert resp.base_model == "SDXL 1.0"
