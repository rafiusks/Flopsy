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
                available=40 * 1024 * 1024 * 1024)  # 40 GB
            assert choose_quantization(22500) is None

    def test_8bit_when_moderate_memory(self):
        from flopsy.backend_mlx import choose_quantization
        with patch("flopsy.backend_mlx.psutil") as mock_psutil:
            mock_psutil.virtual_memory.return_value = MagicMock(
                available=18 * 1024 * 1024 * 1024)  # 18 GB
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
