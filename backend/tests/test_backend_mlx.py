"""Tests for MLX backend — availability, quantization, routing."""

import pytest
from unittest.mock import patch, MagicMock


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
