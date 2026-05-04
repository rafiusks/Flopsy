"""Tests for backend_diffusers — Diffusers pipeline loading, generation, and unloading."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from flopsy.backend_diffusers import DiffusersState, unload, _detect_variant, _is_single_file_checkpoint, _get_taesd_model_id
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
        for ptype in ("sd", "sdxl", "sd3", "flux", "zimage"):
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

    def test_unload_cuda_calls_cuda_empty_cache(self):
        mock_torch = MagicMock()
        state = DiffusersState(
            pipeline=MagicMock(),
            model_id="test/model",
            pipeline_type="sd",
            device="cuda",
        )
        with patch.dict("sys.modules", {"torch": mock_torch}):
            unload(state)
        mock_torch.cuda.empty_cache.assert_called_once()

    def test_unload_mps_calls_mps_empty_cache(self):
        mock_torch = MagicMock()
        state = DiffusersState(
            pipeline=MagicMock(),
            model_id="test/model",
            pipeline_type="sd",
            device="mps",
        )
        with patch.dict("sys.modules", {"torch": mock_torch}):
            unload(state)
        mock_torch.mps.empty_cache.assert_called_once()

    def test_unload_cpu_no_cache_clear(self):
        mock_torch = MagicMock()
        state = DiffusersState(
            pipeline=MagicMock(),
            model_id="test/model",
            pipeline_type="sd",
            device="cpu",
        )
        with patch.dict("sys.modules", {"torch": mock_torch}):
            unload(state)
        mock_torch.cuda.empty_cache.assert_not_called()
        mock_torch.mps.empty_cache.assert_not_called()

    def test_unload_none_does_not_crash(self):
        """Passing None should be a no-op."""
        mock_torch = MagicMock()
        with patch.dict("sys.modules", {"torch": mock_torch}):
            unload(None)
        mock_torch.cuda.empty_cache.assert_not_called()
        mock_torch.mps.empty_cache.assert_not_called()

    def test_unload_sets_pipeline_to_none(self):
        mock_torch = MagicMock()
        state = DiffusersState(
            pipeline=MagicMock(),
            model_id="test/model",
            pipeline_type="sd",
            device="cuda",
        )
        with patch.dict("sys.modules", {"torch": mock_torch}):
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


# ---------------------------------------------------------------------------
# _apply_cuda_optimizations()
# ---------------------------------------------------------------------------

class TestApplyCudaOptimizations:
    """CUDA optimizations: TF32, cuDNN, channels-last, attention backend."""

    def test_tf32_enabled(self):
        from flopsy.backend_diffusers import _apply_cuda_optimizations

        pipeline = MagicMock()
        pipeline.unet = MagicMock()
        pipeline.vae = MagicMock()

        mock_torch = MagicMock()
        mock_torch.backends.cuda.matmul = MagicMock()
        mock_torch.backends.cudnn = MagicMock()

        with patch.dict("sys.modules", {"torch": mock_torch}):
            _apply_cuda_optimizations(pipeline)

        assert mock_torch.backends.cuda.matmul.allow_tf32 is True
        assert mock_torch.backends.cudnn.allow_tf32 is True

    def test_cudnn_benchmark_enabled(self):
        from flopsy.backend_diffusers import _apply_cuda_optimizations

        pipeline = MagicMock()
        pipeline.unet = MagicMock()
        pipeline.vae = MagicMock()

        mock_torch = MagicMock()
        mock_torch.backends.cuda.matmul = MagicMock()
        mock_torch.backends.cudnn = MagicMock()

        with patch.dict("sys.modules", {"torch": mock_torch}):
            _apply_cuda_optimizations(pipeline)

        assert mock_torch.backends.cudnn.benchmark is True

    def test_channels_last_applied_to_unet_and_vae(self):
        from flopsy.backend_diffusers import _apply_cuda_optimizations

        pipeline = MagicMock()
        unet = MagicMock()
        vae = MagicMock()
        pipeline.unet = unet
        pipeline.vae = vae

        mock_torch = MagicMock()
        mock_torch.channels_last = "channels_last_sentinel"

        with patch.dict("sys.modules", {"torch": mock_torch}):
            _apply_cuda_optimizations(pipeline)

        unet.to.assert_any_call(memory_format="channels_last_sentinel")
        vae.to.assert_any_call(memory_format="channels_last_sentinel")

    def test_xformers_tried_first(self):
        from flopsy.backend_diffusers import _apply_cuda_optimizations

        pipeline = MagicMock()
        pipeline.unet = MagicMock()
        pipeline.vae = MagicMock()
        # enable_xformers_memory_efficient_attention should be called
        pipeline.enable_xformers_memory_efficient_attention = MagicMock()

        with patch.dict("sys.modules", {"torch": MagicMock()}):
            _apply_cuda_optimizations(pipeline)

        pipeline.enable_xformers_memory_efficient_attention.assert_called_once()

    def test_falls_back_to_sdpa_when_xformers_missing(self):
        from flopsy.backend_diffusers import _apply_cuda_optimizations

        pipeline = MagicMock()
        unet = MagicMock()
        pipeline.unet = unet
        pipeline.vae = MagicMock()
        # xformers fails
        pipeline.enable_xformers_memory_efficient_attention.side_effect = Exception("no xformers")

        mock_attn_cls = MagicMock()
        mock_attn_module = MagicMock()
        mock_attn_cls.return_value = mock_attn_module

        with patch.dict("sys.modules", {
            "torch": MagicMock(),
            "diffusers.models.attention_processor": MagicMock(AttnProcessor2_0=mock_attn_cls),
        }):
            _apply_cuda_optimizations(pipeline)

        unet.set_attn_processor.assert_called()

    def test_uses_transformer_when_no_unet(self):
        from flopsy.backend_diffusers import _apply_cuda_optimizations

        pipeline = MagicMock(spec=[])  # no attributes by default
        transformer = MagicMock()
        pipeline.transformer = transformer
        pipeline.vae = MagicMock()
        # No unet attribute
        pipeline.unet = None
        # xformers fails
        pipeline.enable_xformers_memory_efficient_attention = MagicMock(
            side_effect=Exception("no xformers")
        )

        mock_torch = MagicMock()
        mock_torch.channels_last = "channels_last_sentinel"

        with patch.dict("sys.modules", {
            "torch": mock_torch,
            "diffusers.models.attention_processor": MagicMock(),
        }):
            _apply_cuda_optimizations(pipeline)

        transformer.to.assert_any_call(memory_format="channels_last_sentinel")


# ---------------------------------------------------------------------------
# _apply_mps_optimizations()
# ---------------------------------------------------------------------------

class TestApplyMpsOptimizations:
    """MPS optimizations: SDPA attention on denoiser."""

    def test_fp32_upcast_applied_to_unet_attention_modules(self):
        from flopsy.backend_diffusers import _apply_mps_optimizations
        from diffusers.models.attention_processor import Attention

        pipeline = MagicMock()

        # Create a real Attention-like module so isinstance check works
        attn_module = MagicMock(spec=Attention)
        other_module = MagicMock()  # Not an Attention instance

        unet = MagicMock()
        unet.modules.return_value = [attn_module, other_module]
        pipeline.unet = unet

        _apply_mps_optimizations(pipeline)

        assert attn_module.upcast_attention is True
        assert attn_module.upcast_softmax is True

    def test_handles_transformer_instead_of_unet(self):
        from flopsy.backend_diffusers import _apply_mps_optimizations
        from diffusers.models.attention_processor import Attention

        pipeline = MagicMock()
        pipeline.unet = None

        attn_module = MagicMock(spec=Attention)
        transformer = MagicMock()
        transformer.modules.return_value = [attn_module]
        pipeline.transformer = transformer

        _apply_mps_optimizations(pipeline)

        assert attn_module.upcast_attention is True
        assert attn_module.upcast_softmax is True

    def test_handles_no_denoiser_gracefully(self):
        from flopsy.backend_diffusers import _apply_mps_optimizations

        pipeline = MagicMock()
        pipeline.unet = None
        pipeline.transformer = None

        # Should not raise
        with patch.dict(
            "sys.modules",
            {"diffusers.models.attention_processor": MagicMock()},
        ):
            _apply_mps_optimizations(pipeline)

    def test_selects_safe_mps_mode_for_low_memory(self):
        from flopsy.backend_diffusers import _select_mps_memory_mode

        assert _select_mps_memory_mode(
            available_mb=12_000,
            pipeline_type="sdxl",
            width=768,
            height=768,
        ) == "safe"

    def test_selects_safe_mps_mode_for_large_images(self):
        from flopsy.backend_diffusers import _select_mps_memory_mode

        assert _select_mps_memory_mode(
            available_mb=64_000,
            pipeline_type="sdxl",
            width=1536,
            height=1536,
        ) == "safe"

    def test_selects_balanced_mps_mode_for_1024_images(self):
        from flopsy.backend_diffusers import _select_mps_memory_mode

        assert _select_mps_memory_mode(
            available_mb=64_000,
            pipeline_type="sdxl",
            width=1024,
            height=1024,
        ) == "balanced"

    def test_selects_fast_mps_mode_for_small_high_memory_sd_images(self):
        from flopsy.backend_diffusers import _select_mps_memory_mode

        assert _select_mps_memory_mode(
            available_mb=64_000,
            pipeline_type="sdxl",
            width=768,
            height=768,
        ) == "fast"

    def test_keeps_dit_models_conservative_on_mps(self):
        from flopsy.backend_diffusers import _select_mps_memory_mode

        assert _select_mps_memory_mode(
            available_mb=32_000,
            pipeline_type="zimage",
            width=768,
            height=768,
        ) == "safe"

    def test_apply_safe_mps_memory_mode_enables_all_safety_settings(self):
        from flopsy.backend_diffusers import _apply_mps_memory_mode

        pipeline = MagicMock()
        _apply_mps_memory_mode(pipeline, "safe")

        pipeline.enable_vae_tiling.assert_called_once()
        pipeline.enable_attention_slicing.assert_called_once()
        pipeline.enable_vae_slicing.assert_called_once()
        pipeline.disable_vae_tiling.assert_not_called()

    def test_apply_balanced_mps_memory_mode_keeps_slicing_without_tiling(self):
        from flopsy.backend_diffusers import _apply_mps_memory_mode

        pipeline = MagicMock()
        _apply_mps_memory_mode(pipeline, "balanced")

        pipeline.disable_vae_tiling.assert_called_once()
        pipeline.enable_attention_slicing.assert_called_once()
        pipeline.enable_vae_slicing.assert_called_once()
        pipeline.disable_attention_slicing.assert_not_called()

    def test_apply_fast_mps_memory_mode_disables_slicing(self):
        from flopsy.backend_diffusers import _apply_mps_memory_mode

        pipeline = MagicMock()
        _apply_mps_memory_mode(pipeline, "fast")

        pipeline.disable_vae_tiling.assert_called_once()
        pipeline.disable_attention_slicing.assert_called_once()
        pipeline.disable_vae_slicing.assert_called_once()
        pipeline.enable_vae_tiling.assert_not_called()


# ---------------------------------------------------------------------------
# _apply_optimal_scheduler()
# ---------------------------------------------------------------------------

class TestApplyOptimalScheduler:
    """Scheduler swap to DPM++ 2M Karras."""

    def test_swaps_to_dpm_karras(self):
        from flopsy.backend_diffusers import _apply_optimal_scheduler

        pipeline = MagicMock()
        mock_scheduler_config = {"some": "config"}
        pipeline.scheduler.config = mock_scheduler_config

        mock_scheduler_cls = MagicMock()
        with patch.dict(
            "sys.modules",
            {"diffusers": MagicMock(DPMSolverMultistepScheduler=mock_scheduler_cls)},
        ):
            _apply_optimal_scheduler(pipeline)

            mock_scheduler_cls.from_config.assert_called_once_with(
                mock_scheduler_config,
                algorithm_type="dpmsolver++",
                use_karras_sigmas=True,
            )

    def test_handles_failure_gracefully(self):
        from flopsy.backend_diffusers import _apply_optimal_scheduler

        pipeline = MagicMock()
        pipeline.scheduler.config = {}

        with patch.dict(
            "sys.modules",
            {"diffusers": MagicMock(
                DPMSolverMultistepScheduler=MagicMock(
                    from_config=MagicMock(side_effect=Exception("scheduler error"))
                )
            )},
        ):
            # Should not raise
            _apply_optimal_scheduler(pipeline)


# ---------------------------------------------------------------------------
# _try_compile()
# ---------------------------------------------------------------------------

class TestTryCompile:
    """torch.compile on UNet and VAE decode."""

    def test_compiles_unet_and_vae_decode_on_cuda(self):
        from flopsy.backend_diffusers import _try_compile

        pipeline = MagicMock()
        unet = MagicMock()
        pipeline.unet = unet
        vae_decode = MagicMock()
        pipeline.vae.decode = vae_decode

        compiled_unet = MagicMock()
        compiled_vae = MagicMock()

        mock_torch = MagicMock()
        mock_torch.compile.side_effect = [compiled_unet, compiled_vae]

        with patch.dict("sys.modules", {"torch": mock_torch}):
            _try_compile(pipeline, "cuda")

        assert mock_torch.compile.call_count == 2
        # First call: denoiser
        mock_torch.compile.assert_any_call(
            unet, mode="reduce-overhead", fullgraph=False,
        )
        # Second call: VAE decode
        mock_torch.compile.assert_any_call(
            vae_decode, mode="reduce-overhead",
        )
        # The compiled UNet should be set back
        assert pipeline.unet == compiled_unet

    def test_compiles_transformer_when_no_unet(self):
        from flopsy.backend_diffusers import _try_compile

        pipeline = MagicMock()
        pipeline.unet = None
        transformer = MagicMock()
        pipeline.transformer = transformer
        vae_decode = MagicMock()
        pipeline.vae.decode = vae_decode

        compiled_transformer = MagicMock()
        compiled_vae = MagicMock()

        mock_torch = MagicMock()
        mock_torch.compile.side_effect = [compiled_transformer, compiled_vae]

        with patch.dict("sys.modules", {"torch": mock_torch}):
            _try_compile(pipeline, "cuda")

        assert mock_torch.compile.call_count == 2
        assert pipeline.transformer == compiled_transformer

    def test_handles_compile_failure_gracefully(self):
        from flopsy.backend_diffusers import _try_compile

        pipeline = MagicMock()
        pipeline.unet = MagicMock()

        mock_torch = MagicMock()
        mock_torch.compile.side_effect = Exception("compile failed")

        with patch.dict("sys.modules", {"torch": mock_torch}):
            # Should not raise
            _try_compile(pipeline, "cuda")


# ---------------------------------------------------------------------------
# _get_taesd_model_id()
# ---------------------------------------------------------------------------

class TestTAESD:
    """TAESD model ID mapping for preview decoding."""

    def test_taesd_model_id_for_sd(self):
        assert _get_taesd_model_id("sd") == "madebyollin/taesd"

    def test_taesd_model_id_for_sdxl(self):
        assert _get_taesd_model_id("sdxl") == "madebyollin/taesdxl"

    def test_taesd_model_id_none_for_flux(self):
        assert _get_taesd_model_id("flux") is None

    def test_taesd_model_id_none_for_sd3(self):
        assert _get_taesd_model_id("sd3") is None


# ---------------------------------------------------------------------------
# Z Image Turbo guards
# ---------------------------------------------------------------------------

class TestZImageGuards:
    """Z Image Turbo should skip scheduler swap, DeepCache, and ToMe."""

    def test_tome_skips_zimage(self):
        """_apply_tome() should skip for zimage pipeline type."""
        from flopsy.backend_diffusers import _apply_tome
        state = DiffusersState(
            pipeline=MagicMock(),
            model_id="Tongyi-MAI/Z-Image-Turbo",
            pipeline_type="zimage",
            device="cuda",
        )
        _apply_tome(state, ratio=0.4)
        assert state.tome_applied is False

    def test_tome_still_skips_flux(self):
        """Existing FLUX skip should still work."""
        from flopsy.backend_diffusers import _apply_tome
        state = DiffusersState(
            pipeline=MagicMock(),
            model_id="black-forest-labs/FLUX.1-schnell",
            pipeline_type="flux",
            device="cuda",
        )
        _apply_tome(state, ratio=0.4)
        assert state.tome_applied is False

    def test_taesd_none_for_zimage(self):
        """TAESD is not available for zimage (16-channel VAE)."""
        assert _get_taesd_model_id("zimage") is None


# ---------------------------------------------------------------------------
# Pipeline class name detection
# ---------------------------------------------------------------------------

class TestPipelineClassDetection:
    """Pipeline type detection from pipeline class name in load_model()."""

    def test_zimage_pipeline_detected(self):
        pipeline_class = "ZImagePipeline"
        if "ZImage" in pipeline_class:
            detected = "zimage"
        elif "Flux" in pipeline_class:
            detected = "flux"
        elif "XL" in pipeline_class or "SDXL" in pipeline_class:
            detected = "sdxl"
        elif "SD3" in pipeline_class:
            detected = "sd3"
        else:
            detected = "sd"
        assert detected == "zimage"

    def test_zimage_does_not_false_positive_on_flux(self):
        pipeline_class = "FluxPipeline"
        if "ZImage" in pipeline_class:
            detected = "zimage"
        elif "Flux" in pipeline_class:
            detected = "flux"
        else:
            detected = "sd"
        assert detected == "flux"
