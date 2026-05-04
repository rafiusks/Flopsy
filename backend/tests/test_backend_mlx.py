"""Tests for MLX backend — availability, quantization, routing."""

import pytest
from unittest.mock import patch, MagicMock

from PIL import Image


class TestIsAvailable:
    def test_returns_bool(self):
        from flopsy.backend_mlx import is_available
        result = is_available()
        assert isinstance(result, bool)


class TestModelMap:
    def test_has_flux_schnell(self):
        from flopsy.backend_mlx import MFLUX_MODEL_MAP
        assert "black-forest-labs/FLUX.1-schnell" in MFLUX_MODEL_MAP

    def test_has_flux_dev(self):
        from flopsy.backend_mlx import MFLUX_MODEL_MAP
        assert "black-forest-labs/FLUX.1-dev" in MFLUX_MODEL_MAP

    def test_sd_models_not_in_map(self):
        from flopsy.backend_mlx import MFLUX_MODEL_MAP
        assert "runwayml/stable-diffusion-v1-5" not in MFLUX_MODEL_MAP
        assert "stabilityai/stable-diffusion-xl-base-1.0" not in MFLUX_MODEL_MAP


class TestNoCfgModels:
    def test_schnell_is_no_cfg(self):
        from flopsy.backend_mlx import NO_CFG_MODELS
        assert "schnell" in NO_CFG_MODELS

    def test_dev_is_not_no_cfg(self):
        from flopsy.backend_mlx import NO_CFG_MODELS
        assert "dev" not in NO_CFG_MODELS


class TestChooseQuantization:
    def test_no_quantization_when_plenty_of_memory(self):
        from flopsy.backend_mlx import choose_quantization
        with patch("flopsy.backend_mlx.psutil") as mock_psutil:
            mock_psutil.virtual_memory.return_value = MagicMock(
                available=55 * 1024 * 1024 * 1024)  # 55 GB — usable ~52GB > 45GB runtime_fp16
            assert choose_quantization(22500) is None

    def test_8bit_when_moderate_memory(self):
        from flopsy.backend_mlx import choose_quantization
        with patch("flopsy.backend_mlx.psutil") as mock_psutil:
            mock_psutil.virtual_memory.return_value = MagicMock(
                available=30 * 1024 * 1024 * 1024)  # 30 GB — usable ~26.7GB >= 22.5GB runtime_q8, < 45GB runtime_fp16
            assert choose_quantization(22500) == 8

    def test_4bit_when_low_memory(self):
        from flopsy.backend_mlx import choose_quantization
        with patch("flopsy.backend_mlx.psutil") as mock_psutil:
            mock_psutil.virtual_memory.return_value = MagicMock(
                available=8 * 1024 * 1024 * 1024)  # 8 GB
            assert choose_quantization(22500) == 4


class TestMLXState:
    def test_state_holds_fields(self):
        from flopsy.backend_mlx import MLXState
        state = MLXState(model=MagicMock(), model_id="test", mflux_name="schnell", quantize=8)
        assert state.model_id == "test"
        assert state.quantize == 8


class TestLoadModel:
    def test_rejects_unsupported_model(self):
        from flopsy.backend_mlx import load_model
        with pytest.raises(ValueError, match="not supported"):
            load_model("runwayml/stable-diffusion-v1-5")


class _CallbackRegistry:
    def __init__(self):
        self.in_loop = []

    def register(self, callback):
        self.in_loop.append(callback)


class _FakeMfluxModel:
    def __init__(self):
        self.callbacks = _CallbackRegistry()
        self.generated_callback_counts = []

    def generate_image(self, **kwargs):
        self.generated_callback_counts.append(len(self.callbacks.in_loop))
        for callback in list(self.callbacks.in_loop):
            callback.call_in_loop(0, kwargs["seed"], kwargs["prompt"], None, None, None)
        return Image.new("RGB", (4, 4), "white")


class TestGenerateCallbacks:
    def test_step_reporter_does_not_accumulate_between_generations(self):
        from flopsy.backend_mlx import MLXState, generate

        model = _FakeMfluxModel()
        existing_callback = MagicMock()
        model.callbacks.in_loop.append(existing_callback)
        state = MLXState(
            model=model,
            model_id="test/model",
            mflux_name="schnell",
            quantize=None,
        )
        steps = []

        with patch.dict("sys.modules", {"mlx.core": MagicMock()}):
            generate(
                state,
                prompt="prompt",
                width=64,
                height=64,
                steps=2,
                seed=1,
                step_callback=lambda current, total, preview=None: steps.append(
                    (current, total)
                ),
            )
            generate(
                state,
                prompt="prompt",
                width=64,
                height=64,
                steps=2,
                seed=2,
                step_callback=lambda current, total, preview=None: steps.append(
                    (current, total)
                ),
            )

        assert model.generated_callback_counts == [2, 2]
        assert model.callbacks.in_loop == [existing_callback]
        assert steps == [(1, 2), (1, 2)]


class TestZImageTurboMLX:
    def test_z_image_turbo_in_model_map(self):
        from flopsy.backend_mlx import MFLUX_MODEL_MAP
        assert "Tongyi-MAI/Z-Image-Turbo" in MFLUX_MODEL_MAP
        assert MFLUX_MODEL_MAP["Tongyi-MAI/Z-Image-Turbo"] == "z_image_turbo"

    def test_z_image_turbo_in_model_sizes(self):
        from flopsy.backend_mlx import MODEL_SIZES_MB
        assert "z_image_turbo" in MODEL_SIZES_MB
        assert MODEL_SIZES_MB["z_image_turbo"] == 12000

    def test_z_image_turbo_is_no_cfg(self):
        from flopsy.backend_mlx import NO_CFG_MODELS
        assert "z_image_turbo" in NO_CFG_MODELS

    def test_z_image_turbo_in_model_classes(self):
        from flopsy.backend_mlx import _MODEL_CLASSES
        assert "z_image_turbo" in _MODEL_CLASSES
        mod_path, cls_name = _MODEL_CLASSES["z_image_turbo"]
        assert "z_image" in mod_path
        assert cls_name == "ZImage"

    def test_z_image_turbo_quantization_32gb(self):
        """32 GB Mac should select bf16 (no quantization) for Z Image Turbo."""
        from flopsy.backend_mlx import choose_quantization
        with patch("flopsy.backend_mlx.psutil") as mock_psutil:
            mock_psutil.virtual_memory.return_value = MagicMock(
                available=32 * 1024 * 1024 * 1024)  # 32 GB
            assert choose_quantization(12000) is None

    def test_z_image_turbo_quantization_16gb(self):
        """16 GB Mac should select q8 for Z Image Turbo."""
        from flopsy.backend_mlx import choose_quantization
        with patch("flopsy.backend_mlx.psutil") as mock_psutil:
            mock_psutil.virtual_memory.return_value = MagicMock(
                available=16 * 1024 * 1024 * 1024)  # 16 GB
            assert choose_quantization(12000) == 8

    def test_z_image_turbo_quantization_8gb(self):
        """8 GB Mac should select q4 for Z Image Turbo."""
        from flopsy.backend_mlx import choose_quantization
        with patch("flopsy.backend_mlx.psutil") as mock_psutil:
            mock_psutil.virtual_memory.return_value = MagicMock(
                available=8 * 1024 * 1024 * 1024)  # 8 GB
            assert choose_quantization(12000) == 4
