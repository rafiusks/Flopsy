"""Tests for Hugging Face download variant discovery."""

from dataclasses import dataclass
from pathlib import Path
from unittest.mock import MagicMock


@dataclass
class _Sibling:
    rfilename: str
    size: int


def test_list_variants_prefers_nested_diffusers_folder_for_multivariant_repo(
    tmp_path,
) -> None:
    from flopsy.sources import DownloadManager

    mb = 1024 * 1024
    fake_info = MagicMock()
    fake_info.siblings = [
        _Sibling("README.md", 1 * mb),
        _Sibling("diffusers/model_index.json", 1 * mb),
        _Sibling("diffusers/transformer/model.safetensors", 10 * mb),
        _Sibling("diffusers/text_encoder/model.safetensors", 4 * mb),
        _Sibling("aio/z-anime-base-aio-fp8.safetensors", 20 * mb),
        _Sibling("gguf/z-anime-base-q4_k_s.gguf", 8 * mb),
    ]

    manager = DownloadManager(Path(tmp_path))
    manager._hf.api.model_info = MagicMock(return_value=fake_info)

    variants = manager.list_variants("user/repo")

    assert variants == [
        {
            "key": "diffusers",
            "precision": "mixed",
            "format": "diffusers",
            "total_size_mb": 15,
            "file_count": 3,
            "label": "Diffusers pipeline — recommended for Flopsy",
        }
    ]


def test_list_repo_files_for_nested_diffusers_variant_excludes_comfyui_alternatives(
    tmp_path,
) -> None:
    from flopsy.sources import DownloadManager

    mb = 1024 * 1024
    fake_info = MagicMock()
    fake_info.siblings = [
        _Sibling("diffusers/model_index.json", 1 * mb),
        _Sibling("diffusers/transformer/model.safetensors", 10 * mb),
        _Sibling("aio/z-anime-base-aio-fp8.safetensors", 20 * mb),
        _Sibling("gguf/z-anime-base-q4_k_s.gguf", 8 * mb),
    ]

    manager = DownloadManager(Path(tmp_path))
    manager._hf.api.model_info = MagicMock(return_value=fake_info)

    files = manager._list_repo_files("user/repo", "diffusers")

    assert [f["filename"] for f in files] == [
        "diffusers/model_index.json",
        "diffusers/transformer/model.safetensors",
    ]


def test_is_downloaded_accepts_nested_diffusers_weights(tmp_path) -> None:
    from flopsy.sources import DownloadManager
    from flopsy.utils import safe_model_name

    model_dir = tmp_path / safe_model_name("SeeSee21/Z-Anime")
    weights_dir = model_dir / "diffusers" / "transformer"
    weights_dir.mkdir(parents=True)
    (model_dir / "diffusers" / "model_index.json").write_text("{}")
    (weights_dir / "model.safetensors").write_bytes(b"x" * 100)

    manager = DownloadManager(Path(tmp_path))

    assert manager.is_downloaded("SeeSee21/Z-Anime") is True
