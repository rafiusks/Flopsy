"""Tests for engine.py — dispatch orchestrator."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

from flopsy.engine import (
    BackendMetrics,
    GenerationRequest,
    GenerationResult,
    InferenceEngine,
)


# ---------------------------------------------------------------------------
# BackendMetrics dataclass
# ---------------------------------------------------------------------------

class TestBackendMetrics:
    def test_metrics_dataclass(self):
        m = BackendMetrics(
            time_seconds=4.2,
            iterations_per_second=5.95,
            peak_memory_mb=3200,
            backend_name="mflux-q8",
        )
        assert m.time_seconds == 4.2
        assert m.backend_name == "mflux-q8"
        assert m.iterations_per_second == 5.95
        assert m.peak_memory_mb == 3200


# ---------------------------------------------------------------------------
# GenerationResult dataclass — new fields
# ---------------------------------------------------------------------------

class TestGenerationResult:
    def test_new_metric_fields(self):
        r = GenerationResult(
            image_base64="abc123",
            seed_used=42,
            time_seconds=3.5,
            model_id="test/model",
            gallery_id="20260404_120000_abcdef01",
            iterations_per_second=5.7,
            peak_memory_mb=4096,
            backend_name="diffusers-mps",
        )
        assert r.iterations_per_second == 5.7
        assert r.peak_memory_mb == 4096
        assert r.backend_name == "diffusers-mps"

    def test_metric_fields_default_to_zero(self):
        r = GenerationResult(
            image_base64="abc",
            seed_used=1,
            time_seconds=1.0,
            model_id="test/model",
        )
        assert r.iterations_per_second == 0.0
        assert r.peak_memory_mb == 0
        assert r.backend_name == ""


# ---------------------------------------------------------------------------
# _use_mlx dispatch
# ---------------------------------------------------------------------------

class TestDispatch:
    def test_use_mlx_returns_false_on_cuda(self, cuda_profile):
        engine = InferenceEngine(profile=cuda_profile)
        assert engine._use_mlx("black-forest-labs/FLUX.1-schnell") is False

    def test_use_mlx_returns_false_on_cpu(self, cpu_profile):
        engine = InferenceEngine(profile=cpu_profile)
        assert engine._use_mlx("black-forest-labs/FLUX.1-schnell") is False

    def test_use_mlx_returns_false_for_sd_model_on_mps(self, mps_profile):
        """SD models are not in MFLUX_MODEL_MAP — should return False."""
        engine = InferenceEngine(profile=mps_profile)
        assert engine._use_mlx("runwayml/stable-diffusion-v1-5") is False


class TestMLXDispatch:
    @patch("flopsy.engine.backend_mlx_available", True)
    def test_use_mlx_true_for_flux_schnell_on_mps(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._use_mlx("black-forest-labs/FLUX.1-schnell") is True

    @patch("flopsy.engine.backend_mlx_available", True)
    def test_use_mlx_true_for_flux_dev_on_mps(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._use_mlx("black-forest-labs/FLUX.1-dev") is True

    @patch("flopsy.engine.backend_mlx_available", True)
    def test_use_mlx_false_for_sd_on_mps(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._use_mlx("runwayml/stable-diffusion-v1-5") is False

    @patch("flopsy.engine.backend_mlx_available", True)
    def test_use_mlx_false_for_flux_on_cuda(self, cuda_profile):
        engine = InferenceEngine(profile=cuda_profile)
        assert engine._use_mlx("black-forest-labs/FLUX.1-schnell") is False

    @patch("flopsy.engine.backend_mlx_available", False)
    def test_use_mlx_false_when_mlx_not_available(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._use_mlx("black-forest-labs/FLUX.1-schnell") is False


# ---------------------------------------------------------------------------
# _detect_pipeline_type
# ---------------------------------------------------------------------------

class TestDetectPipelineType:
    def test_detects_flux_from_model_id(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._detect_pipeline_type("black-forest-labs/FLUX.1-schnell") == "flux"

    def test_detects_sdxl_from_model_id(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._detect_pipeline_type("stabilityai/stable-diffusion-xl-base-1.0") == "sdxl"

    def test_detects_sd3_from_model_id(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._detect_pipeline_type("stabilityai/stable-diffusion-3.5-large") == "sd3"

    def test_defaults_to_sd(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._detect_pipeline_type("Lykon/dreamshaper-8") == "sd"

    def test_no_false_positive_xl_in_pixel(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._detect_pipeline_type("some/pixel-art-model") == "sd"

    def test_detects_arch_from_featured_models(self, mps_profile):
        """Featured models with arch field should be detected directly."""
        engine = InferenceEngine(profile=mps_profile)
        assert engine._detect_pipeline_type("black-forest-labs/FLUX.1-schnell") == "flux"
        assert engine._detect_pipeline_type("stabilityai/stable-diffusion-xl-base-1.0") == "sdxl"
        assert engine._detect_pipeline_type("stabilityai/stable-diffusion-3.5-large") == "sd3"
        assert engine._detect_pipeline_type("runwayml/stable-diffusion-v1-5") == "sd"

    def test_detects_flux_from_model_index_json(self, mps_profile, tmp_path):
        """When a local model has model_index.json with FluxPipeline, detect as flux."""
        engine = InferenceEngine(profile=mps_profile, models_dir=str(tmp_path))
        model_dir = tmp_path / "test--flux-model"
        model_dir.mkdir()
        (model_dir / "model_index.json").write_text(json.dumps({
            "_class_name": "FluxPipeline",
        }))
        assert engine._detect_pipeline_type("test/flux-model") == "flux"

    def test_detects_sdxl_from_model_index_json(self, mps_profile, tmp_path):
        engine = InferenceEngine(profile=mps_profile, models_dir=str(tmp_path))
        model_dir = tmp_path / "test--sdxl-model"
        model_dir.mkdir()
        (model_dir / "model_index.json").write_text(json.dumps({
            "_class_name": "StableDiffusionXLPipeline",
        }))
        assert engine._detect_pipeline_type("test/sdxl-model") == "sdxl"

    def test_model_index_takes_precedence_over_heuristic(self, mps_profile, tmp_path):
        """model_index.json should override the model ID heuristic."""
        engine = InferenceEngine(profile=mps_profile, models_dir=str(tmp_path))
        # Model name says "flux" but config says SD
        model_dir = tmp_path / "test--flux-fake"
        model_dir.mkdir()
        (model_dir / "model_index.json").write_text(json.dumps({
            "_class_name": "StableDiffusionPipeline",
        }))
        assert engine._detect_pipeline_type("test/flux-fake") == "sd"

    def test_detects_zimage_from_model_index_json(self, mps_profile, tmp_path):
        engine = InferenceEngine(profile=mps_profile, models_dir=str(tmp_path))
        model_dir = tmp_path / "test--zimage-model"
        model_dir.mkdir()
        (model_dir / "model_index.json").write_text(json.dumps({
            "_class_name": "ZImagePipeline",
        }))
        assert engine._detect_pipeline_type("test/zimage-model") == "zimage"

    def test_detects_zimage_from_heuristic(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._detect_pipeline_type("someone/z-image-turbo-custom") == "zimage"


# ---------------------------------------------------------------------------
# load_model / unload
# ---------------------------------------------------------------------------

class TestLoadModel:
    def test_returns_already_loaded_when_same_model(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        engine._current_model_id = "test/model"
        engine._active_backend = "diffusers"
        result = engine.load_model("test/model")
        assert result["status"] == "already_loaded"
        assert result["backend"] == "diffusers"

    @patch("flopsy.backend_diffusers.load_model")
    def test_loads_via_diffusers_backend(self, mock_load, mps_profile, tmp_path):
        mock_state = MagicMock()
        mock_load.return_value = mock_state

        # Create model directory with a dummy file so the path-exists + non-empty check passes
        model_dir = tmp_path / "test--model"
        model_dir.mkdir()
        (model_dir / "model_index.json").write_text("{}")

        engine = InferenceEngine(profile=mps_profile, models_dir=str(tmp_path))
        result = engine.load_model("test/model")

        assert result["backend"] == "diffusers"
        assert result["status"] == "loaded"
        assert engine._active_backend == "diffusers"
        assert engine._current_model_id == "test/model"
        mock_load.assert_called_once()

    @patch("flopsy.backend_diffusers.load_model")
    @patch("flopsy.backend_diffusers.unload")
    def test_unloads_previous_before_loading_new(self, mock_unload, mock_load, mps_profile, tmp_path):
        mock_state_old = MagicMock()
        mock_state_new = MagicMock()
        mock_load.return_value = mock_state_new

        # Create model directory with a dummy file so the path-exists + non-empty check passes
        new_model_dir = tmp_path / "new--model"
        new_model_dir.mkdir()
        (new_model_dir / "model_index.json").write_text("{}")

        engine = InferenceEngine(profile=mps_profile, models_dir=str(tmp_path))
        engine._diff_state = mock_state_old
        engine._active_backend = "diffusers"
        engine._current_model_id = "old/model"

        engine.load_model("new/model")

        mock_unload.assert_called_once_with(mock_state_old)
        assert engine._current_model_id == "new/model"


class TestUnload:
    @patch("flopsy.backend_diffusers.unload")
    def test_unload_diffusers(self, mock_unload, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        state = MagicMock()
        engine._diff_state = state
        engine._active_backend = "diffusers"
        engine._current_model_id = "test/model"

        engine.unload()

        mock_unload.assert_called_once_with(state)
        assert engine._diff_state is None
        assert engine._active_backend is None
        assert engine._current_model_id is None

    def test_unload_when_nothing_loaded(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        # Should not raise
        engine.unload()
        assert engine._active_backend is None


# ---------------------------------------------------------------------------
# _save_to_gallery
# ---------------------------------------------------------------------------

class TestSaveToGallery:
    def test_saves_png_and_json(self, mps_profile, tmp_path):
        from PIL import Image

        engine = InferenceEngine(profile=mps_profile, gallery_dir=str(tmp_path))
        image = Image.new("RGB", (64, 64), color="red")
        request = GenerationRequest(
            model_id="test/model",
            prompt="a red square",
            width=64,
            height=64,
        )
        metrics = BackendMetrics(
            time_seconds=1.5,
            iterations_per_second=13.3,
            peak_memory_mb=2048,
            backend_name="diffusers-mps",
        )
        gallery_id = engine._save_to_gallery(image, request, seed=42, metrics=metrics)

        # Check files exist
        assert (tmp_path / f"{gallery_id}.png").exists()
        assert (tmp_path / f"{gallery_id}.json").exists()

        # Check metadata content
        meta = json.loads((tmp_path / f"{gallery_id}.json").read_text())
        assert meta["prompt"] == "a red square"
        assert meta["model_id"] == "test/model"
        assert meta["seed"] == 42
        assert meta["iterations_per_second"] == 13.3
        assert meta["peak_memory_mb"] == 2048
        assert meta["backend_name"] == "diffusers-mps"


# ---------------------------------------------------------------------------
# Engine init
# ---------------------------------------------------------------------------

class TestEngineInit:
    def test_device_resolution_cuda(self, cuda_profile):
        engine = InferenceEngine(profile=cuda_profile)
        assert engine._device == "cuda"

    def test_device_resolution_mps(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._device == "mps"

    def test_device_resolution_cpu(self, cpu_profile):
        engine = InferenceEngine(profile=cpu_profile)
        assert engine._device == "cpu"

    def test_gallery_dir_created(self, mps_profile, tmp_path):
        gallery_dir = tmp_path / "gallery"
        _engine = InferenceEngine(profile=mps_profile, gallery_dir=str(gallery_dir))
        assert gallery_dir.exists()


# ---------------------------------------------------------------------------
# RESOLUTION_LIMITS — zimage entry
# ---------------------------------------------------------------------------

class TestResolutionLimitsZImage:
    def test_zimage_resolution_limits_exist(self):
        from flopsy.engine import RESOLUTION_LIMITS
        assert "zimage" in RESOLUTION_LIMITS
        assert RESOLUTION_LIMITS["zimage"]["native"] == 1024
        assert RESOLUTION_LIMITS["zimage"]["max"] == 1536


# ---------------------------------------------------------------------------
# Fast-gen step clamp — pipeline-type-aware
# ---------------------------------------------------------------------------

class TestFastGenStepClamp:
    def test_zimage_allows_9_steps(self, mps_profile):
        """Z Image Turbo default 9 steps should NOT be clamped to 8."""
        engine = InferenceEngine(profile=mps_profile)
        engine._active_backend = "diffusers"
        engine._current_model_id = "Tongyi-MAI/Z-Image-Turbo"
        request = GenerationRequest(
            model_id="Tongyi-MAI/Z-Image-Turbo",
            prompt="test",
            steps=9,
            save_to_gallery=False,
        )

        model_meta = engine._get_featured_model_meta(request.model_id)
        is_fast_gen = getattr(model_meta, 'fast_gen', False) if model_meta else False
        assert is_fast_gen is True

        if is_fast_gen:
            pipeline_type = getattr(model_meta, 'arch', 'sd') if model_meta else 'sd'
            max_fast_steps = 9 if pipeline_type == "zimage" else 8
            if request.steps > max_fast_steps:
                request.steps = max_fast_steps

        assert request.steps == 9  # NOT clamped

    def test_sdxl_turbo_still_clamps_to_8(self, mps_profile):
        """SDXL Turbo should still clamp at 8 steps."""
        engine = InferenceEngine(profile=mps_profile)
        request = GenerationRequest(
            model_id="stabilityai/sdxl-turbo",
            prompt="test",
            steps=10,
            save_to_gallery=False,
        )

        model_meta = engine._get_featured_model_meta(request.model_id)
        is_fast_gen = getattr(model_meta, 'fast_gen', False) if model_meta else False
        assert is_fast_gen is True

        if is_fast_gen:
            pipeline_type = getattr(model_meta, 'arch', 'sd') if model_meta else 'sd'
            max_fast_steps = 9 if pipeline_type == "zimage" else 8
            if request.steps > max_fast_steps:
                request.steps = max_fast_steps

        assert request.steps == 8  # Clamped to 8

    def test_zimage_clamps_at_10_to_9(self, mps_profile):
        """Z Image Turbo at 10 steps should be clamped to 9."""
        engine = InferenceEngine(profile=mps_profile)
        request = GenerationRequest(
            model_id="Tongyi-MAI/Z-Image-Turbo",
            prompt="test",
            steps=10,
            save_to_gallery=False,
        )

        model_meta = engine._get_featured_model_meta(request.model_id)
        is_fast_gen = getattr(model_meta, 'fast_gen', False) if model_meta else False

        if is_fast_gen:
            pipeline_type = getattr(model_meta, 'arch', 'sd') if model_meta else 'sd'
            max_fast_steps = 9 if pipeline_type == "zimage" else 8
            if request.steps > max_fast_steps:
                request.steps = max_fast_steps

        assert request.steps == 9  # Clamped to 9, not 8
