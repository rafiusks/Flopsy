"""Tests for backend_diffusers — Diffusers pipeline loading, generation, and unloading."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from flopsy.backend_diffusers import DiffusersState, unload, _detect_variant, _is_single_file_checkpoint
from flopsy.engine import BackendMetrics


# ---------------------------------------------------------------------------
# DiffusersState dataclass
# ---------------------------------------------------------------------------

class TestDiffusersState:
    """DiffusersState holds the right fields with correct defaults."""

    def test_fields_exist(self):
        state = DiffusersState(
            pipeline=MagicMock(),
            model_id="stabilityai/stable-diffusion-xl-base-1.0",
            pipeline_type="sdxl",
            device="cuda",
        )
        assert state.pipeline is not None
        assert state.model_id == "stabilityai/stable-diffusion-xl-base-1.0"
        assert state.pipeline_type == "sdxl"
        assert state.device == "cuda"

    def test_all_pipeline_types(self):
        for ptype in ("sd", "sdxl", "sd3", "flux"):
            state = DiffusersState(
                pipeline=MagicMock(),
                model_id="test/model",
                pipeline_type=ptype,
                device="cpu",
            )
            assert state.pipeline_type == ptype

    def test_all_device_types(self):
        for device in ("cuda", "mps", "cpu"):
            state = DiffusersState(
                pipeline=MagicMock(),
                model_id="test/model",
                pipeline_type="sd",
                device=device,
            )
            assert state.device == device


# ---------------------------------------------------------------------------
# BackendMetrics dataclass
# ---------------------------------------------------------------------------

class TestBackendMetrics:
    """BackendMetrics has the expected fields."""

    def test_fields(self):
        m = BackendMetrics(
            time_seconds=1.23,
            iterations_per_second=4.56,
            peak_memory_mb=2048,
            backend_name="diffusers-cuda",
        )
        assert m.time_seconds == 1.23
        assert m.iterations_per_second == 4.56
        assert m.peak_memory_mb == 2048
        assert m.backend_name == "diffusers-cuda"


# ---------------------------------------------------------------------------
# unload()
# ---------------------------------------------------------------------------

class TestUnload:
    """unload() clears the right device cache and handles None gracefully."""

    @patch("flopsy.backend_diffusers.torch")
    def test_unload_cuda_calls_cuda_empty_cache(self, mock_torch):
        state = DiffusersState(
            pipeline=MagicMock(),
            model_id="test/model",
            pipeline_type="sd",
            device="cuda",
        )
        unload(state)
        mock_torch.cuda.empty_cache.assert_called_once()

    @patch("flopsy.backend_diffusers.torch")
    def test_unload_mps_calls_mps_empty_cache(self, mock_torch):
        state = DiffusersState(
            pipeline=MagicMock(),
            model_id="test/model",
            pipeline_type="sd",
            device="mps",
        )
        unload(state)
        mock_torch.mps.empty_cache.assert_called_once()

    @patch("flopsy.backend_diffusers.torch")
    def test_unload_cpu_no_cache_clear(self, mock_torch):
        state = DiffusersState(
            pipeline=MagicMock(),
            model_id="test/model",
            pipeline_type="sd",
            device="cpu",
        )
        unload(state)
        mock_torch.cuda.empty_cache.assert_not_called()
        mock_torch.mps.empty_cache.assert_not_called()

    @patch("flopsy.backend_diffusers.torch")
    def test_unload_none_does_not_crash(self, mock_torch):
        """Passing None should be a no-op."""
        unload(None)
        mock_torch.cuda.empty_cache.assert_not_called()
        mock_torch.mps.empty_cache.assert_not_called()

    @patch("flopsy.backend_diffusers.torch")
    def test_unload_sets_pipeline_to_none(self, mock_torch):
        state = DiffusersState(
            pipeline=MagicMock(),
            model_id="test/model",
            pipeline_type="sd",
            device="cuda",
        )
        unload(state)
        assert state.pipeline is None


# ---------------------------------------------------------------------------
# _detect_variant()
# ---------------------------------------------------------------------------

class TestDetectVariant:

    def test_returns_fp16_when_fp16_safetensors_exist(self, tmp_path):
        subdir = tmp_path / "unet"
        subdir.mkdir()
        (subdir / "model.fp16.safetensors").touch()
        assert _detect_variant(str(tmp_path)) == "fp16"

    def test_returns_none_for_no_fp16_files(self, tmp_path):
        subdir = tmp_path / "unet"
        subdir.mkdir()
        (subdir / "model.safetensors").touch()
        assert _detect_variant(str(tmp_path)) is None

    def test_returns_none_for_non_directory(self, tmp_path):
        f = tmp_path / "model.safetensors"
        f.touch()
        assert _detect_variant(str(f)) is None


# ---------------------------------------------------------------------------
# _is_single_file_checkpoint()
# ---------------------------------------------------------------------------

class TestIsSingleFileCheckpoint:

    def test_returns_true_for_single_file(self, tmp_path):
        (tmp_path / "v1-5-pruned.safetensors").touch()
        assert _is_single_file_checkpoint(str(tmp_path)) is True

    def test_returns_false_with_model_index(self, tmp_path):
        (tmp_path / "v1-5-pruned.safetensors").touch()
        (tmp_path / "model_index.json").touch()
        assert _is_single_file_checkpoint(str(tmp_path)) is False

    def test_returns_false_for_non_directory(self, tmp_path):
        f = tmp_path / "model.safetensors"
        f.touch()
        assert _is_single_file_checkpoint(str(f)) is False

    def test_returns_false_for_no_safetensors(self, tmp_path):
        (tmp_path / "config.json").touch()
        assert _is_single_file_checkpoint(str(tmp_path)) is False
