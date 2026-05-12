"""Tests for the extended /api/models/local payload."""

import json
from pathlib import Path

from fastapi.testclient import TestClient


def _make_diffusers_model(root: Path, name: str, *, fp16: bool = True) -> Path:
    d = root / name
    d.mkdir()
    (d / "model_index.json").write_text(
        json.dumps(
            {
                "_class_name": "StableDiffusionXLPipeline"
                if "xl" in name.lower()
                else "StableDiffusionPipeline",
            }
        )
    )
    weight = d / ("model.fp16.safetensors" if fp16 else "model.safetensors")
    weight.write_bytes(b"x" * 1024 * 100)  # 100 KB
    return d


def _make_single_file_lora(root: Path, name: str) -> Path:
    p = root / f"{name}.safetensors"
    p.write_bytes(b"x" * 1024 * 50)
    return p


def test_get_local_models_returns_arch_model_type_format(
    tmp_path: Path, monkeypatch
) -> None:
    from flopsy.sources import DownloadManager

    _make_diffusers_model(tmp_path, "sd15-model")
    _make_diffusers_model(tmp_path, "sdxl-model")

    mgr = DownloadManager()
    mgr.models_dir = tmp_path

    rows = mgr.get_local_models()
    by_id = {r["id"]: r for r in rows}

    assert by_id["sd15-model"]["arch"] in ("sd15", "sd")
    assert by_id["sdxl-model"]["arch"] == "sdxl"
    for r in rows:
        assert r["model_type"] == "checkpoint"
        assert r["format"] == "fp16"


def test_get_local_models_includes_is_loaded_and_last_used(
    tmp_path: Path, monkeypatch
) -> None:
    from flopsy.sources import DownloadManager

    _make_diffusers_model(tmp_path, "model_a")
    _make_diffusers_model(tmp_path, "model_b")

    mgr = DownloadManager()
    mgr.models_dir = tmp_path

    state_file = tmp_path / "library_state.json"
    state_file.write_text(json.dumps({"model_a": 1700000000.0}))
    monkeypatch.setattr("flopsy.library_state.DEFAULT_PATH", state_file)

    rows = mgr.get_local_models(current_loaded_id="model_b")
    by_id = {r["id"]: r for r in rows}

    assert by_id["model_a"]["is_loaded"] is False
    assert by_id["model_b"]["is_loaded"] is True
    assert by_id["model_a"]["last_used_at"] == 1700000000.0
    assert by_id["model_b"]["last_used_at"] is None


def test_get_local_models_classifies_single_file_lora(tmp_path: Path) -> None:
    from flopsy.sources import DownloadManager

    _make_single_file_lora(tmp_path, "my-lora")

    mgr = DownloadManager()
    mgr.models_dir = tmp_path

    rows = mgr.get_local_models()
    # Single-file safetensors at the root should be picked up
    assert len(rows) == 1
    assert rows[0]["model_type"] == "lora"


def test_get_local_models_unknown_arch_falls_to_other(tmp_path: Path) -> None:
    from flopsy.sources import DownloadManager

    d = tmp_path / "weird-model"
    d.mkdir()
    (d / "model_index.json").write_text(
        json.dumps({"_class_name": "SomeUnknownPipeline"})
    )
    (d / "model.safetensors").write_bytes(b"x" * 100)

    mgr = DownloadManager()
    mgr.models_dir = tmp_path

    rows = mgr.get_local_models()
    assert rows[0]["arch"] == "other"


def test_list_local_models_route_normalizes_engine_id_for_is_loaded(
    tmp_path: Path, monkeypatch
) -> None:
    """When the engine holds 'org/repo', the route must normalize before comparing."""
    from flopsy import server as server_module

    # Create an HF-style local model directory (with -- in the name)
    _make_diffusers_model(tmp_path, "org--repo")

    with TestClient(server_module.app) as client:
        services = server_module.app.state.services
        # Override the download_mgr.models_dir and the engine.current_model_id
        original_models_dir = services.download_mgr.models_dir
        services.download_mgr.models_dir = tmp_path
        try:

            class FakeEngine:
                current_model_id = "org/repo"

                def unload(self):
                    pass

            monkeypatch.setattr(services, "engine", FakeEngine())

            r = client.get("/api/models/local")
            assert r.status_code == 200
            rows = r.json()
            row = next((r for r in rows if r["id"] == "org--repo"), None)
            assert row is not None
            assert row["is_loaded"] is True
        finally:
            services.download_mgr.models_dir = original_models_dir


def test_get_local_models_z_image_heuristic_does_not_override_sdxl(
    tmp_path: Path,
) -> None:
    """A folder name containing 'z-image' must not override a real SDXL classification."""
    from flopsy.sources import DownloadManager

    _make_diffusers_model(tmp_path, "sdxl-z-image-finetune")
    mgr = DownloadManager()
    mgr.models_dir = tmp_path
    rows = mgr.get_local_models()
    assert rows[0]["arch"] == "sdxl"


def test_get_local_models_classifies_nested_diffusers_pipeline(tmp_path: Path) -> None:
    from flopsy.sources import DownloadManager

    d = tmp_path / "SeeSee21--Z-Anime" / "diffusers"
    d.mkdir(parents=True)
    (d / "model_index.json").write_text(json.dumps({"_class_name": "ZImagePipeline"}))
    (d / "transformer").mkdir()
    (d / "transformer" / "model.safetensors").write_bytes(b"x" * 100)

    mgr = DownloadManager()
    mgr.models_dir = tmp_path

    rows = mgr.get_local_models()
    assert len(rows) == 1
    assert rows[0]["arch"] == "z-image"
    assert rows[0]["model_type"] == "checkpoint"
    assert rows[0]["format"] == "diffusers"
