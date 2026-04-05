# ML Inference Performance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dual-backend inference engine (MLX + Diffusers) with WebSocket live preview, performance metrics, and TAESD image previews.

**Architecture:** Engine becomes a dispatch layer over two backends: `backend_mlx.py` (mflux for FLUX/DiT models on Apple Silicon) and `backend_diffusers.py` (Diffusers for SD/SDXL/everything else). WebSocket replaces HTTP polling for generation, enabling step-by-step progress and cancel. TAESD provides live image previews during Diffusers generation.

**Tech Stack:** Python (FastAPI, mflux, diffusers, torch), TypeScript (React 19), WebSocket (native FastAPI/Starlette)

**Spec:** `docs/superpowers/specs/2026-04-04-ml-perf-design.md` — contains complete code for all backend modules. Reference it for full implementations.

---

## File Map

### New Files
| File | Responsibility |
|------|---------------|
| `backend/flopsy/backend_diffusers.py` | Diffusers pipeline: load, optimize, generate, unload |
| `backend/flopsy/backend_mlx.py` | mflux wrapper: load, generate, unload (Apple Silicon only) |
| `src/hooks/useGenerate.ts` | WebSocket-based generation hook with progress + cancel |
| `backend/tests/test_engine.py` | Engine dispatch + metrics tests |
| `backend/tests/test_backend_diffusers.py` | Diffusers optimization tests |
| `backend/tests/test_backend_mlx.py` | MLX backend tests |
| `backend/tests/test_websocket.py` | WebSocket endpoint tests |
| `backend/tests/conftest.py` | Shared fixtures |

### Modified Files
| File | Changes |
|------|---------|
| `backend/flopsy/engine.py` | Rewrite: dispatch layer over backends, BackendMetrics, gallery, routing |
| `backend/flopsy/hardware.py:79-81` | Fix MPS VRAM estimation (report actual RAM, not 75%) |
| `backend/flopsy/server.py:99-104,136-169` | Add WebSocket endpoint, update GenerateResponse with metrics |
| `backend/flopsy/sources.py:56-88,121-295` | Set pipeline_type on FEATURED_MODELS entries |
| `src/lib/api.ts:49-55` | Add metrics fields to GenerateResponse |
| `src/hooks/useBackend.ts:100-126` | Deprecate old useGenerate (replaced by useGenerate.ts) |
| `src/components/GenerateView.tsx` | WebSocket progress bar, cancel button, metrics display, TAESD preview |
| `src/components/ModelBrowser.tsx` | MLX badge on FLUX model cards |
| `src/App.tsx:36,124-137,217-232` | Wire new useGenerate hook |
| `backend/pyproject.toml` | Add mflux optional dependency group |

---

## Task 1: Test Infrastructure + Shared Fixtures

**Files:**
- Create: `backend/tests/__init__.py`
- Create: `backend/tests/conftest.py`

- [ ] **Step 1: Create test directory and conftest**

```python
# backend/tests/__init__.py
# (empty)
```

```python
# backend/tests/conftest.py
"""Shared test fixtures for Flopsy backend tests."""

import pytest
from unittest.mock import MagicMock, patch
from flopsy.hardware import SystemProfile, GPUInfo, Accelerator


@pytest.fixture
def mps_profile():
    """Apple Silicon hardware profile (18 GB unified memory)."""
    return SystemProfile(
        os="darwin",
        arch="arm64",
        ram_mb=18432,
        gpus=[GPUInfo(
            name="Apple Silicon (M3 Pro)",
            vram_mb=18432,
            accelerator=Accelerator.MPS,
        )],
        recommended_accelerator=Accelerator.MPS,
    )


@pytest.fixture
def cuda_profile():
    """NVIDIA CUDA hardware profile (8 GB VRAM)."""
    return SystemProfile(
        os="linux",
        arch="x86_64",
        ram_mb=32768,
        gpus=[GPUInfo(
            name="NVIDIA RTX 4070",
            vram_mb=8192,
            accelerator=Accelerator.CUDA,
            compute_capability="8.9",
        )],
        recommended_accelerator=Accelerator.CUDA,
    )


@pytest.fixture
def cpu_profile():
    """CPU-only hardware profile."""
    return SystemProfile(
        os="linux",
        arch="x86_64",
        ram_mb=16384,
        gpus=[],
        recommended_accelerator=Accelerator.CPU,
    )
```

- [ ] **Step 2: Verify test infrastructure works**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/ -v --co`
Expected: conftest.py collected, 0 tests (no test files yet), no import errors.

- [ ] **Step 3: Commit**

```bash
git add backend/tests/__init__.py backend/tests/conftest.py
git commit -m "test: add test infrastructure with hardware profile fixtures"
```

---

## Task 2: Extract backend_diffusers.py from engine.py

**Files:**
- Create: `backend/flopsy/backend_diffusers.py`
- Create: `backend/tests/test_backend_diffusers.py`
- Modify: `backend/flopsy/engine.py` (will be rewritten in Task 4)

This task extracts the pipeline loading, generation, and unloading logic from `engine.py` (lines 69-300) into a standalone module. No optimizations yet — pure extraction to verify behavior is preserved.

- [ ] **Step 1: Write tests for DiffusersState and core functions**

```python
# backend/tests/test_backend_diffusers.py
"""Tests for Diffusers backend — load, generate, unload."""

import pytest
from unittest.mock import MagicMock, patch, PropertyMock
from flopsy.backend_diffusers import DiffusersState, unload


class TestDiffusersState:
    def test_state_holds_pipeline_and_metadata(self):
        mock_pipeline = MagicMock()
        state = DiffusersState(
            pipeline=mock_pipeline,
            model_id="test/model",
            pipeline_type="sd",
            device="mps",
        )
        assert state.pipeline is mock_pipeline
        assert state.model_id == "test/model"
        assert state.pipeline_type == "sd"
        assert state.device == "mps"


class TestUnload:
    @patch("flopsy.backend_diffusers.torch")
    def test_unload_clears_mps_cache(self, mock_torch):
        state = DiffusersState(
            pipeline=MagicMock(),
            model_id="test/model",
            pipeline_type="sd",
            device="mps",
        )
        unload(state)
        mock_torch.mps.empty_cache.assert_called_once()

    @patch("flopsy.backend_diffusers.torch")
    def test_unload_clears_cuda_cache(self, mock_torch):
        state = DiffusersState(
            pipeline=MagicMock(),
            model_id="test/model",
            pipeline_type="sd",
            device="cuda",
        )
        unload(state)
        mock_torch.cuda.empty_cache.assert_called_once()

    def test_unload_none_state_is_safe(self):
        unload(None)  # Should not raise
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/test_backend_diffusers.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'flopsy.backend_diffusers'`

- [ ] **Step 3: Create backend_diffusers.py**

Extract from `engine.py` lines 69-300. The key structural change: functions are module-level (not methods on a class), and state is held in a `DiffusersState` dataclass instead of `self._pipeline`.

Reference spec Section 5 for complete code. Key elements:

```python
# backend/flopsy/backend_diffusers.py
"""
HuggingFace Diffusers inference backend.
Handles: all CUDA devices, MPS fallback for non-FLUX models, CPU fallback.
"""

from __future__ import annotations
import gc, time, logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class DiffusersState:
    pipeline: object
    model_id: str
    pipeline_type: str      # "sd", "sdxl", "sd3", "flux"
    device: str             # "cuda", "mps", "cpu"


def load_model(
    model_id: str,
    model_path: str,
    device: str,
    dtype,
    vram_mb: int,
    pipeline_type: str = "sd",
    is_single_file: bool = False,
) -> DiffusersState:
    """Load a diffusion model with memory optimizations."""
    import torch
    from diffusers import AutoPipelineForText2Image

    if is_single_file:
        pipeline = _load_single_file(model_path, dtype)
    else:
        variant = _detect_variant(model_path)
        load_kwargs = {
            "torch_dtype": dtype,
            "safety_checker": None,
            "requires_safety_checker": False,
        }
        if variant:
            load_kwargs["variant"] = variant
            logger.info(f"Detected {variant} variant weights")
        pipeline = AutoPipelineForText2Image.from_pretrained(
            model_path, **load_kwargs,
        )

    # Memory optimization tiers
    if device == "mps":
        pipeline = pipeline.to(device)
        if vram_mb < 10000:
            pipeline.enable_attention_slicing()
            pipeline.enable_vae_slicing()
            logger.info("MPS: attention + VAE slicing (low unified memory)")
    elif device == "cuda":
        if vram_mb < 4000:
            pipeline.enable_sequential_cpu_offload()
            logger.info("CUDA: sequential CPU offloading (very low VRAM)")
        else:
            pipeline = pipeline.to(device)
            if vram_mb < 8000:
                pipeline.enable_attention_slicing()
                pipeline.enable_vae_slicing()
            elif vram_mb < 12000:
                pipeline.enable_attention_slicing()
    else:
        pipeline = pipeline.to(device)

    # Detect pipeline type from loaded class
    class_name = type(pipeline).__name__
    if "Flux" in class_name:
        pipeline_type = "flux"
    elif "XL" in class_name or "SDXL" in class_name:
        pipeline_type = "sdxl"
    elif "SD3" in class_name:
        pipeline_type = "sd3"

    return DiffusersState(
        pipeline=pipeline, model_id=model_id,
        pipeline_type=pipeline_type, device=device,
    )


def generate(
    state: DiffusersState,
    prompt: str,
    negative_prompt: str,
    width: int,
    height: int,
    steps: int,
    guidance_scale: float,
    seed: int,
    step_callback=None,
):
    """Returns (PIL.Image, BackendMetrics)."""
    import torch
    from flopsy.engine import BackendMetrics

    gen_device = "cpu" if state.device == "mps" else state.device
    generator = torch.Generator(device=gen_device).manual_seed(seed)

    pipe_kwargs = {
        "prompt": prompt,
        "width": width,
        "height": height,
        "num_inference_steps": steps,
        "generator": generator,
    }

    if state.pipeline_type == "flux":
        pipe_kwargs["guidance_scale"] = (
            0.0 if "schnell" in state.model_id.lower() else 3.5)
    else:
        pipe_kwargs["negative_prompt"] = negative_prompt or None
        pipe_kwargs["guidance_scale"] = guidance_scale

    if step_callback:
        def _cb(pipe, step_index, timestep, callback_kwargs):
            step_callback(step_index, steps, None)
            return callback_kwargs
        pipe_kwargs["callback_on_step_end"] = _cb
        pipe_kwargs["callback_on_step_end_tensor_inputs"] = ["latents"]

    # VAE tiling for high-res
    if (width > 768 or height > 768) and hasattr(state.pipeline, 'enable_vae_tiling'):
        state.pipeline.enable_vae_tiling()

    start = time.perf_counter()
    result = state.pipeline(**pipe_kwargs)
    elapsed = time.perf_counter() - start

    image = result.images[0]

    peak_mem = 0
    if state.device == "cuda":
        peak_mem = torch.cuda.max_memory_allocated() // (1024 * 1024)
        torch.cuda.reset_peak_memory_stats()

    metrics = BackendMetrics(
        time_seconds=round(elapsed, 2),
        iterations_per_second=round(steps / elapsed, 2) if elapsed > 0 else 0,
        peak_memory_mb=peak_mem,
        backend_name=f"diffusers-{state.device}",
    )
    return image, metrics


def unload(state: DiffusersState | None) -> None:
    """Free GPU memory."""
    import torch
    if state is not None:
        device = state.device
        del state.pipeline
        if device == "cuda":
            torch.cuda.empty_cache()
        elif device == "mps":
            torch.mps.empty_cache()
    gc.collect()
    logger.info("Diffusers model unloaded")


def _detect_variant(path: str) -> str | None:
    """Detect if a local model uses fp16 variant filenames."""
    from pathlib import Path
    p = Path(path)
    if not p.is_dir():
        return None
    if any(p.rglob("*.fp16.safetensors")) or any(p.rglob("*.fp16.bin")):
        return "fp16"
    return None


def _is_single_file_checkpoint(path: str) -> bool:
    """Check if path is a single-file checkpoint (Civitai style)."""
    from pathlib import Path
    p = Path(path)
    if not p.is_dir():
        return False
    has_pipeline_config = (p / "model_index.json").exists() or (p / "config.json").exists()
    has_safetensors = any(p.glob("*.safetensors"))
    return has_safetensors and not has_pipeline_config


def _load_single_file(checkpoint_dir: str, dtype):
    """Load a single-file .safetensors checkpoint (Civitai models)."""
    from pathlib import Path
    from diffusers import StableDiffusionXLPipeline, StableDiffusionPipeline

    safetensors = list(Path(checkpoint_dir).glob("*.safetensors"))
    if not safetensors:
        raise ValueError(f"No .safetensors files found in {checkpoint_dir}")

    checkpoint = str(safetensors[0])
    logger.info(f"Loading single-file checkpoint: {checkpoint}")

    try:
        return StableDiffusionXLPipeline.from_single_file(
            checkpoint, torch_dtype=dtype)
    except Exception:
        logger.info("SDXL load failed, trying SD 1.5 pipeline")
        return StableDiffusionPipeline.from_single_file(
            checkpoint, torch_dtype=dtype)
```

Note: This references `BackendMetrics` from `flopsy.engine` which doesn't exist yet. We'll create it in Task 4. For now, create a temporary forward reference — or create the dataclass in this step and move it later. Better approach: define `BackendMetrics` in `engine.py` now (minimal change) so the import works.

Add to current `engine.py` after line 42:

```python
@dataclass
class BackendMetrics:
    time_seconds: float
    iterations_per_second: float
    peak_memory_mb: int
    backend_name: str
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/test_backend_diffusers.py -v`
Expected: 3 passed (TestDiffusersState, TestUnload x2 + none safety)

- [ ] **Step 5: Verify backend still starts**

Run: `lsof -ti:18423 | xargs kill -9 2>/dev/null; sleep 1; /Users/rafael/Code/Flopsy/backend/.venv/bin/flopsy-backend &`
Then: `sleep 3 && curl -s http://127.0.0.1:18423/api/health`
Expected: `{"status":"ok","version":"0.1.0"}`

- [ ] **Step 6: Commit**

```bash
git add backend/flopsy/backend_diffusers.py backend/flopsy/engine.py backend/tests/test_backend_diffusers.py
git commit -m "refactor: extract Diffusers pipeline logic into backend_diffusers.py"
```

---

## Task 3: Add Diffusers Optimizations

**Files:**
- Modify: `backend/flopsy/backend_diffusers.py`
- Modify: `backend/tests/test_backend_diffusers.py`

Add the optimization functions from spec Section 5: attention backends, scheduler swap, torch.compile (CUDA only), warmup, CUDA scaffolding, and MPS-specific tweaks. These are applied in `load_model()` after the pipeline is created and moved to device.

- [ ] **Step 1: Write tests for optimization functions**

```python
# Add to backend/tests/test_backend_diffusers.py

from flopsy.backend_diffusers import (
    _apply_cuda_optimizations,
    _apply_mps_optimizations,
    _apply_optimal_scheduler,
    _try_compile,
)


class TestApplyCudaOptimizations:
    @patch("flopsy.backend_diffusers.torch")
    def test_enables_tf32(self, mock_torch):
        pipeline = MagicMock()
        pipeline.unet = MagicMock()
        pipeline.vae = MagicMock()
        _apply_cuda_optimizations(pipeline)
        assert mock_torch.backends.cuda.matmul.allow_tf32 is True
        assert mock_torch.backends.cudnn.allow_tf32 is True
        assert mock_torch.backends.cudnn.benchmark is True

    @patch("flopsy.backend_diffusers.torch")
    def test_applies_channels_last_to_unet(self, mock_torch):
        pipeline = MagicMock()
        pipeline.unet = MagicMock()
        pipeline.vae = MagicMock()
        _apply_cuda_optimizations(pipeline)
        pipeline.unet.to.assert_called_once_with(
            memory_format=mock_torch.channels_last)

    @patch("flopsy.backend_diffusers.torch")
    def test_tries_xformers_first(self, mock_torch):
        pipeline = MagicMock()
        pipeline.unet = MagicMock()
        pipeline.vae = MagicMock()
        _apply_cuda_optimizations(pipeline)
        pipeline.enable_xformers_memory_efficient_attention.assert_called_once()

    @patch("flopsy.backend_diffusers.torch")
    def test_falls_back_to_sdpa_when_xformers_missing(self, mock_torch):
        pipeline = MagicMock()
        pipeline.unet = MagicMock()
        pipeline.vae = MagicMock()
        pipeline.enable_xformers_memory_efficient_attention.side_effect = ImportError
        with patch("flopsy.backend_diffusers.AttnProcessor2_0") as mock_attn:
            _apply_cuda_optimizations(pipeline)
            pipeline.unet.set_attn_processor.assert_called_once()


class TestApplyMpsOptimizations:
    def test_applies_sdpa_to_unet(self):
        pipeline = MagicMock()
        pipeline.unet = MagicMock()
        with patch("flopsy.backend_diffusers.AttnProcessor2_0") as mock_attn:
            _apply_mps_optimizations(pipeline)
            pipeline.unet.set_attn_processor.assert_called_once()

    def test_handles_transformer_instead_of_unet(self):
        pipeline = MagicMock(spec=[])  # No unet attribute
        pipeline.transformer = MagicMock()
        # Should use transformer when unet is absent
        with patch("flopsy.backend_diffusers.AttnProcessor2_0"):
            _apply_mps_optimizations(pipeline)


class TestApplyOptimalScheduler:
    def test_swaps_to_dpm_karras(self):
        pipeline = MagicMock()
        pipeline.scheduler.config = {"some": "config"}
        with patch("flopsy.backend_diffusers.DPMSolverMultistepScheduler") as mock_sched:
            mock_sched.from_config.return_value = MagicMock()
            _apply_optimal_scheduler(pipeline)
            mock_sched.from_config.assert_called_once_with(
                {"some": "config"},
                algorithm_type="dpmsolver++",
                use_karras_sigmas=True,
            )

    def test_handles_scheduler_swap_failure(self):
        pipeline = MagicMock()
        pipeline.scheduler.config = {}
        with patch("flopsy.backend_diffusers.DPMSolverMultistepScheduler") as mock_sched:
            mock_sched.from_config.side_effect = Exception("unsupported")
            _apply_optimal_scheduler(pipeline)  # Should not raise


class TestTryCompile:
    @patch("flopsy.backend_diffusers.torch")
    def test_compile_cuda_only(self, mock_torch):
        pipeline = MagicMock()
        pipeline.unet = MagicMock()
        pipeline.vae = MagicMock()
        pipeline.vae.decode = MagicMock()
        _try_compile(pipeline, "cuda")
        assert mock_torch.compile.call_count == 2  # UNet + VAE decode

    @patch("flopsy.backend_diffusers.torch")
    def test_compile_handles_failure_gracefully(self, mock_torch):
        pipeline = MagicMock()
        pipeline.unet = MagicMock()
        pipeline.vae = MagicMock()
        mock_torch.compile.side_effect = Exception("compile failed")
        _try_compile(pipeline, "cuda")  # Should not raise
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/test_backend_diffusers.py -v -k "Optimization or Mps or Scheduler or Compile"`
Expected: FAIL — functions not defined yet

- [ ] **Step 3: Add optimization functions to backend_diffusers.py**

Add after the `unload()` function. Reference spec Section 5 for complete implementations of:

- `_apply_cuda_optimizations(pipeline)` — TF32, cuDNN benchmark, channels-last, xformers/SDPA
- `_apply_mps_optimizations(pipeline)` — SDPA only
- `_apply_optimal_scheduler(pipeline)` — DPM++ 2M Karras
- `_try_compile(pipeline, device)` — torch.compile on UNet + VAE decode, CUDA only
- `_warmup(pipeline, device, dtype)` — 1-step 256x256 throwaway with output_type="latent"

Also add the `AttnProcessor2_0` and `DPMSolverMultistepScheduler` imports (lazy, inside functions or at top with try/except).

Wire these into `load_model()` after the memory optimization tiers block. The ordering comment from the spec is critical:

```python
    # --- Optimization order matters! Do NOT reorder. ---
    # 1. Attention backend must come before torch.compile
    # 2. channels_last must come before torch.compile
    # 3. Scheduler swap must come before any forward pass (including warmup)
    # 4. torch.compile must come after all other pipeline modifications
    # 5. Warmup must come after torch.compile

    # Step 1: Attention + channels_last
    if device == "cuda":
        _apply_cuda_optimizations(pipeline)
    elif device == "mps":
        _apply_mps_optimizations(pipeline)

    # Step 2: Scheduler (before any forward pass)
    if pipeline_type != "flux":
        _apply_optimal_scheduler(pipeline)

    # Step 3: torch.compile (CUDA ONLY)
    if device == "cuda":
        _try_compile(pipeline, device)

    # Step 4: Warmup pass
    if device == "cuda":
        _warmup(pipeline, device, dtype)
```

Important: `_try_compile` must NOT be called on MPS — spec Section 5 has a warning: "torch.compile on MPS causes silent hangs and incorrect outputs."

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/test_backend_diffusers.py -v`
Expected: All tests pass

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/backend_diffusers.py backend/tests/test_backend_diffusers.py
git commit -m "feat: add Diffusers optimizations (attention, scheduler, compile, warmup)"
```

---

## Task 4: Fix hardware.py MPS VRAM Estimation

**Files:**
- Modify: `backend/flopsy/hardware.py:79-81`
- Create: `backend/tests/test_hardware.py`

The 75% heuristic on line 81 causes unnecessary attention slicing on Apple Silicon.

- [ ] **Step 1: Write test**

```python
# backend/tests/test_hardware.py
"""Tests for hardware detection."""

from unittest.mock import patch, MagicMock
from flopsy.hardware import detect_mps


class TestDetectMps:
    @patch("flopsy.hardware.platform")
    @patch("flopsy.hardware.psutil")
    def test_reports_full_system_ram_not_75_percent(self, mock_psutil, mock_platform):
        """Apple Silicon unified memory: GPU can access ALL system memory."""
        mock_psutil.virtual_memory.return_value = MagicMock(
            total=18 * 1024 * 1024 * 1024  # 18 GB
        )
        mock_platform.processor.return_value = "arm"

        with patch("flopsy.hardware.torch") as mock_torch:
            mock_torch.backends.mps.is_available.return_value = True
            gpus = detect_mps()

        assert len(gpus) == 1
        assert gpus[0].vram_mb == 18432  # Full 18 GB, not 13824 (75%)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/test_hardware.py -v`
Expected: FAIL — assert 13824 == 18432

- [ ] **Step 3: Fix detect_mps in hardware.py**

Change `backend/flopsy/hardware.py` lines 79-81 from:

```python
            unified_mem = psutil.virtual_memory().total // (1024 * 1024)
            # Apple Silicon shares RAM with GPU; ~75% is typically available
            estimated_gpu_mem = int(unified_mem * 0.75)
```

to:

```python
            total_mem = psutil.virtual_memory().total // (1024 * 1024)
            # Apple Silicon unified memory: GPU can access ALL system memory.
            # Report total — the engine's memory tiers are tuned for unified memory.
```

And change `vram_mb=estimated_gpu_mem` to `vram_mb=total_mem`.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/test_hardware.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/hardware.py backend/tests/test_hardware.py
git commit -m "fix: report actual system RAM for Apple Silicon (not 75% heuristic)"
```

---

## Task 5: Rewrite engine.py as Dispatch Orchestrator

**Files:**
- Modify: `backend/flopsy/engine.py` (full rewrite)
- Create: `backend/tests/test_engine.py`

The engine becomes a thin dispatch layer. It picks the right backend, calls it, saves to gallery, and returns results with metrics. Reference spec Section 6 for complete code.

- [ ] **Step 1: Write tests for engine dispatch**

```python
# backend/tests/test_engine.py
"""Tests for inference engine dispatch and routing."""

import pytest
from unittest.mock import patch, MagicMock
from flopsy.engine import InferenceEngine, GenerationRequest, BackendMetrics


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


class TestDispatch:
    def test_use_mlx_returns_false_on_cuda(self, cuda_profile):
        engine = InferenceEngine(profile=cuda_profile)
        assert engine._use_mlx("black-forest-labs/FLUX.1-schnell") is False

    def test_use_mlx_returns_false_on_cpu(self, cpu_profile):
        engine = InferenceEngine(profile=cpu_profile)
        assert engine._use_mlx("black-forest-labs/FLUX.1-schnell") is False

    def test_use_mlx_returns_false_for_sd_model_on_mps(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._use_mlx("runwayml/stable-diffusion-v1-5") is False

    @patch("flopsy.engine.backend_mlx_available", False)
    def test_use_mlx_returns_false_when_mflux_not_installed(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._use_mlx("black-forest-labs/FLUX.1-schnell") is False


class TestDetectPipelineType:
    def test_detects_flux_from_model_id(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._detect_pipeline_type("black-forest-labs/FLUX.1-schnell") == "flux"
        assert engine._detect_pipeline_type("black-forest-labs/FLUX.1-dev") == "flux"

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
        """'pixel' should not match as 'xl'."""
        engine = InferenceEngine(profile=mps_profile)
        assert engine._detect_pipeline_type("some/pixel-art-model") == "sd"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/test_engine.py -v`
Expected: FAIL — `_use_mlx` and `_detect_pipeline_type` don't exist on the old engine

- [ ] **Step 3: Rewrite engine.py**

Replace `engine.py` entirely with the dispatch orchestrator from spec Section 6. Key elements:

```python
"""
Inference engine — dispatch layer over MLX and Diffusers backends.
"""

from __future__ import annotations

import io
import json
import base64
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from dataclasses import dataclass
from typing import Callable, Optional

from PIL import Image
from flopsy.hardware import SystemProfile, Accelerator, detect_hardware
from flopsy.sources import FEATURED_MODELS

logger = logging.getLogger(__name__)

# Check mflux availability at import time (not per-call)
try:
    from flopsy import backend_mlx
    backend_mlx_available = backend_mlx.is_available()
except ImportError:
    backend_mlx_available = False


@dataclass
class BackendMetrics:
    time_seconds: float
    iterations_per_second: float
    peak_memory_mb: int
    backend_name: str  # "mflux", "mflux-q4", "diffusers-cuda", "diffusers-mps"


@dataclass
class GenerationRequest:
    model_id: str
    prompt: str
    negative_prompt: str = ""
    width: int = 512
    height: int = 512
    steps: int = 20
    guidance_scale: float = 7.5
    seed: int | None = None


@dataclass
class GenerationResult:
    image_base64: str
    seed_used: int
    time_seconds: float
    model_id: str
    gallery_id: str = ""
    iterations_per_second: float = 0.0
    peak_memory_mb: int = 0
    backend_name: str = ""


StepCallback = Callable[[int, int, Optional[Image.Image]], None]


class InferenceEngine:
    def __init__(self, profile: SystemProfile | None = None,
                 models_dir: str | None = None, gallery_dir: str | None = None):
        self.profile = profile or detect_hardware()
        self.models_dir = Path(models_dir) if models_dir else Path.home() / ".flopsy" / "models"
        self.gallery_dir = Path(gallery_dir) if gallery_dir else Path.home() / ".flopsy" / "gallery"
        self.gallery_dir.mkdir(parents=True, exist_ok=True)

        self._mlx_state = None
        self._diff_state = None
        self._active_backend: str | None = None
        self._current_model_id: str | None = None

        self._device = self._resolve_device()
        self._dtype = self._resolve_dtype()

    # ... _resolve_device, _resolve_dtype, _resolve_model_path from current engine.py

    def _use_mlx(self, model_id: str) -> bool:
        if self._device != "mps":
            return False
        if not backend_mlx_available:
            return False
        try:
            from flopsy.backend_mlx import MFLUX_MODEL_MAP
            return model_id in MFLUX_MODEL_MAP
        except ImportError:
            return False

    def _detect_pipeline_type(self, model_id: str) -> str:
        # 1. Check featured models registry
        for fm in FEATURED_MODELS:
            if fm.id == model_id and hasattr(fm, 'pipeline_type'):
                pt = fm.pipeline_type
                if hasattr(pt, 'value'):
                    pt = pt.value  # Handle enum
                # Map PipelineType enum values to our strings
                return self._pipeline_type_str(model_id)

        # 2. Check local model_index.json
        local_path = self._resolve_model_path(model_id)
        index_path = Path(local_path) / "model_index.json"
        if index_path.exists():
            config = json.loads(index_path.read_text())
            cls = config.get("_class_name", "")
            if "Flux" in cls: return "flux"
            if "XL" in cls or "SDXL" in cls: return "sdxl"
            if "SD3" in cls: return "sd3"
            return "sd"

        # 3. Heuristic from model ID
        mid = model_id.lower()
        if "flux" in mid: return "flux"
        if "sdxl" in mid or mid.endswith("-xl") or "/xl-" in mid or "-xl-" in mid: return "sdxl"
        if "sd3" in mid or "stable-diffusion-3" in mid: return "sd3"
        return "sd"

    def load_model(self, model_id: str, on_progress=None) -> dict:
        # Dispatch to MLX or Diffusers — see spec Section 6
        ...

    def generate(self, request: GenerationRequest,
                 step_callback: StepCallback | None = None) -> GenerationResult:
        # Dispatch to active backend, save to gallery — see spec Section 6
        ...

    def unload(self) -> None:
        # Unload whichever backend is active — see spec Section 6
        ...

    def _save_to_gallery(self, image: Image.Image, request, seed, metrics) -> str:
        # Gallery saving logic extracted from current generate() lines 264-281
        ...
```

The full implementation should follow spec Section 6 exactly. The `load_model` method includes the MLX-with-Diffusers-fallback pattern, and `generate` dispatches to the active backend.

- [ ] **Step 4: Update server.py to use new engine API**

`server.py` line 136-169 (`/api/generate` endpoint) needs to handle the new `step_callback` parameter and `BackendMetrics` fields. For now, keep the REST endpoint working without step_callback (WebSocket will add it in Task 7).

The `generate` route's `run_in_executor` call stays the same — the engine's `generate()` signature is compatible.

Update `GenerateResponse` (server.py line 99-104) to include new fields:

```python
class GenerateResponse(BaseModel):
    gallery_id: str
    image_url: str
    seed_used: int
    time_seconds: float
    model_id: str
    iterations_per_second: float = 0.0
    peak_memory_mb: int = 0
    backend_name: str = ""
```

Update the `/api/generate` route to pass these new fields from `GenerationResult`.

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/test_engine.py -v`
Expected: All pass

- [ ] **Step 6: Verify backend starts and generation works**

Run: `lsof -ti:18423 | xargs kill -9 2>/dev/null; sleep 1; /Users/rafael/Code/Flopsy/backend/.venv/bin/flopsy-backend &`
Then: `sleep 3 && curl -s http://127.0.0.1:18423/api/health`
Expected: `{"status":"ok","version":"0.1.0"}`

- [ ] **Step 7: Commit**

```bash
git add backend/flopsy/engine.py backend/flopsy/server.py backend/tests/test_engine.py
git commit -m "refactor: rewrite engine.py as dispatch orchestrator with BackendMetrics"
```

---

## Task 6: Update Frontend API Types and Show Metrics

**Files:**
- Modify: `src/lib/api.ts:49-55`
- Modify: `src/components/GenerateView.tsx:69-81`
- Modify: `src/styles.css`

- [ ] **Step 1: Add metrics fields to TypeScript interfaces**

In `src/lib/api.ts`, update `GenerateResponse` (lines 49-55):

```typescript
interface GenerateResponse {
  gallery_id: string;
  image_url: string;
  seed_used: number;
  time_seconds: number;
  model_id: string;
  iterations_per_second: number;
  peak_memory_mb: number;
  backend_name: string;
}
```

- [ ] **Step 2: Add metrics display to GenerateView.tsx**

After the result image display (around line 81), add:

```tsx
{result && (
  <div className="gen__metrics">
    <span className="gen__metric">{result.time_seconds}s</span>
    <span className="gen__metric">
      {result.iterations_per_second.toFixed(1)} it/s
    </span>
    {result.peak_memory_mb > 0 && (
      <span className="gen__metric">
        {(result.peak_memory_mb / 1024).toFixed(1)} GB peak
      </span>
    )}
    <span className="gen__metric gen__metric--backend">
      {result.backend_name.startsWith("mflux") ? "MLX" :
       result.backend_name.includes("cuda") ? "CUDA" :
       result.backend_name.includes("mps") ? "MPS" : result.backend_name}
    </span>
  </div>
)}
```

- [ ] **Step 3: Add CSS for metrics**

In `src/styles.css`:

```css
.gen__metrics {
  display: flex;
  gap: 12px;
  padding: 8px 0;
  font-size: 12px;
  color: var(--text-secondary, #888);
}
.gen__metric {
  display: flex;
  align-items: center;
  gap: 4px;
}
.gen__metric--backend {
  font-weight: 600;
  color: var(--text-primary, #ccc);
}
```

- [ ] **Step 4: Verify TypeScript compiles**

Run: `cd /Users/rafael/Code/Flopsy && npx tsc --noEmit`
Expected: No errors

- [ ] **Step 5: Commit**

```bash
git add src/lib/api.ts src/components/GenerateView.tsx src/styles.css
git commit -m "feat: show generation metrics (it/s, time, backend) after generation"
```

---

## Task 7: WebSocket Endpoint in server.py

**Files:**
- Modify: `backend/flopsy/server.py`
- Create: `backend/tests/test_websocket.py`

Add the `/ws/generate` WebSocket endpoint from spec Section 8. This is the most complex new backend code — it bridges async WebSocket I/O with sync-threaded inference via a queue-based sender pattern.

- [ ] **Step 1: Write WebSocket test**

```python
# backend/tests/test_websocket.py
"""Tests for WebSocket generation endpoint."""

import pytest
import json
from unittest.mock import patch, MagicMock, AsyncMock
from fastapi.testclient import TestClient
from flopsy.server import app, GenerationCancelled


class TestGenerationCancelled:
    def test_is_exception(self):
        exc = GenerationCancelled()
        assert isinstance(exc, Exception)


class TestWebSocketEndpoint:
    def test_websocket_accepts_connection(self):
        """Basic smoke test — connection accepted, invalid request returns error."""
        client = TestClient(app)
        with client.websocket_connect("/ws/generate") as ws:
            ws.send_json({"model_id": "", "prompt": ""})
            response = ws.receive_json()
            # Should get an error for empty model_id or validation failure
            assert response["type"] in ("error", "started")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/test_websocket.py -v`
Expected: FAIL — no WebSocket endpoint exists yet

- [ ] **Step 3: Add WebSocket endpoint to server.py**

Add imports at the top of `server.py`:

```python
import threading
from fastapi import WebSocket, WebSocketDisconnect
```

Add the `GenerationCancelled` exception class:

```python
class GenerationCancelled(Exception):
    pass
```

Add the WebSocket endpoint. Reference spec Section 8 for the complete implementation. Key design points:
- Uses `threading.Event` (NOT `asyncio.Event`) for cross-thread cancel signaling
- Uses `asyncio.Queue` + sender coroutine for async bridge (not `call_soon_threadsafe`)
- `step_callback` checks cancel event and raises `GenerationCancelled`
- Listener task handles incoming `cancel` messages
- Cleanup in `finally` block drains queue and cancels listener

```python
@app.websocket("/ws/generate")
async def ws_generate(websocket: WebSocket):
    await websocket.accept()
    # ... full implementation from spec Section 8
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/test_websocket.py -v`
Expected: PASS

- [ ] **Step 5: Verify backend starts with new endpoint**

Run: `lsof -ti:18423 | xargs kill -9 2>/dev/null; sleep 1; /Users/rafael/Code/Flopsy/backend/.venv/bin/flopsy-backend &`
Then: `sleep 3 && curl -s http://127.0.0.1:18423/api/health`
Expected: `{"status":"ok","version":"0.1.0"}`

- [ ] **Step 6: Commit**

```bash
git add backend/flopsy/server.py backend/tests/test_websocket.py
git commit -m "feat: add WebSocket /ws/generate endpoint with cancel support"
```

---

## Task 8: Create useGenerate WebSocket Hook

**Files:**
- Create: `src/hooks/useGenerate.ts`
- Modify: `src/hooks/useBackend.ts:100-126` (deprecate old useGenerate)

- [ ] **Step 1: Create the hook**

Reference spec Section 10 for the complete implementation.

```typescript
// src/hooks/useGenerate.ts
import { useState, useRef, useCallback } from "react";

type GenerationEvent =
  | { type: "started"; model_id: string; backend_name: string }
  | { type: "step"; step: number; total_steps: number; preview?: string }
  | { type: "complete"; gallery_id: string; image_url: string; seed_used: number;
      time_seconds: number; iterations_per_second: number; peak_memory_mb: number;
      backend_name: string }
  | { type: "error"; message: string }
  | { type: "cancelled" };

interface GenerateParams {
  model_id: string;
  prompt: string;
  negative_prompt?: string;
  width?: number;
  height?: number;
  steps?: number;
  guidance_scale?: number;
  seed?: number | null;
}

interface GenerateResult {
  gallery_id: string;
  image_url: string;
  seed_used: number;
  time_seconds: number;
  iterations_per_second: number;
  peak_memory_mb: number;
  backend_name: string;
}

export function useGenerate() {
  const wsRef = useRef<WebSocket | null>(null);
  const [status, setStatus] = useState<"idle" | "generating" | "error">("idle");
  const [progress, setProgress] = useState({ step: 0, total: 0 });
  const [preview, setPreview] = useState<string | null>(null);
  const [result, setResult] = useState<GenerateResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const generate = useCallback((params: GenerateParams) => {
    setError(null);
    setResult(null);
    setPreview(null);

    const ws = new WebSocket("ws://127.0.0.1:18423/ws/generate");
    wsRef.current = ws;

    ws.onopen = () => {
      setStatus("generating");
      setProgress({ step: 0, total: params.steps ?? 20 });
      ws.send(JSON.stringify({ type: "generate", ...params }));
    };

    ws.onmessage = (event) => {
      const msg: GenerationEvent = JSON.parse(event.data);
      switch (msg.type) {
        case "step":
          setProgress({ step: msg.step, total: msg.total_steps });
          if (msg.preview) setPreview(`data:image/jpeg;base64,${msg.preview}`);
          break;
        case "complete":
          setResult(msg);
          setStatus("idle");
          ws.close();
          break;
        case "error":
          setError(msg.message);
          setStatus("error");
          ws.close();
          break;
        case "cancelled":
          setStatus("idle");
          ws.close();
          break;
      }
    };

    ws.onerror = () => {
      setError("WebSocket connection failed");
      setStatus("error");
    };
  }, []);

  const cancel = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "cancel" }));
    }
  }, []);

  const reset = useCallback(() => {
    setStatus("idle");
    setResult(null);
    setError(null);
    setPreview(null);
    setProgress({ step: 0, total: 0 });
  }, []);

  return { generate, cancel, reset, status, progress, preview, result, error };
}
```

- [ ] **Step 2: Deprecate old useGenerate in useBackend.ts**

In `src/hooks/useBackend.ts`, add a comment above `useGenerate` (line 100):

```typescript
/**
 * @deprecated Use useGenerate from hooks/useGenerate.ts instead.
 * This REST-based hook doesn't support progress or cancel.
 * Kept for backward compatibility with POST /api/generate.
 */
```

- [ ] **Step 3: Verify TypeScript compiles**

Run: `cd /Users/rafael/Code/Flopsy && npx tsc --noEmit`
Expected: No errors

- [ ] **Step 4: Commit**

```bash
git add src/hooks/useGenerate.ts src/hooks/useBackend.ts
git commit -m "feat: add WebSocket-based useGenerate hook with progress and cancel"
```

---

## Task 9: Wire WebSocket Generation into GenerateView

**Files:**
- Modify: `src/components/GenerateView.tsx`
- Modify: `src/App.tsx:36,124-137,217-232`
- Modify: `src/styles.css`

Replace the old REST-based generation flow with the WebSocket hook. Add progress bar, cancel button, and live preview during generation.

- [ ] **Step 1: Update App.tsx to use new hook**

In `src/App.tsx`, replace the import and usage of `useGenerate` from `useBackend.ts` with the new `useGenerate` from `useGenerate.ts`.

Change line 36 from:
```typescript
const { generating, result, error: genError, generate, reset: resetGen } = useGenerate();
```
to:
```typescript
import { useGenerate } from "@/hooks/useGenerate";
// ...
const { generate, cancel, reset: resetGen, status: genStatus, progress, preview, result: genResult, error: genError } = useGenerate();
```

Update `handleGenerate` (lines 124-137) to use the new hook's `generate` function. The parameters are the same shape.

Update the GenerateView props to pass the new state:
```tsx
<GenerateView
  selectedModel={selectedModel}
  generating={genStatus === "generating"}
  result={genResult}
  error={genError}
  progress={progress}
  preview={preview}
  onGenerate={handleGenerate}
  onCancel={cancel}
/>
```

- [ ] **Step 2: Update GenerateView.tsx props and rendering**

Add to Props interface:
```typescript
interface Props {
  selectedModel: ModelInfo | null;
  generating: boolean;
  result: GenerateResult | null;
  error: string | null;
  progress: { step: number; total: number };
  preview: string | null;
  onGenerate: (prompt: string, negativePrompt: string) => void;
  onCancel: () => void;
}
```

Replace the loading spinner section (lines 59-66) with a progress bar:

```tsx
{generating && (
  <div className="gen__progress">
    <div className="gen__progress-bar">
      <div
        className="gen__progress-fill"
        style={{ width: `${progress.total > 0 ? (progress.step / progress.total) * 100 : 0}%` }}
      />
    </div>
    <div className="gen__progress-label">
      Step {progress.step}/{progress.total}
    </div>
    {preview && (
      <img className="gen__preview" src={preview} alt="Generation preview" />
    )}
    <button className="gen__cancel-btn" onClick={onCancel}>
      Cancel
    </button>
  </div>
)}
```

- [ ] **Step 3: Add CSS for progress bar and cancel**

```css
.gen__progress {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: 24px;
}
.gen__progress-bar {
  width: 100%;
  max-width: 400px;
  height: 6px;
  background: var(--surface-2, #333);
  border-radius: 3px;
  overflow: hidden;
}
.gen__progress-fill {
  height: 100%;
  background: var(--accent, #7c3aed);
  border-radius: 3px;
  transition: width 0.3s ease;
}
.gen__progress-label {
  font-size: 13px;
  color: var(--text-secondary, #888);
}
.gen__preview {
  max-width: 256px;
  border-radius: 8px;
  opacity: 0.8;
}
.gen__cancel-btn {
  padding: 8px 20px;
  border: 1px solid var(--border, #444);
  border-radius: 6px;
  background: transparent;
  color: var(--text-secondary, #888);
  cursor: pointer;
  font-size: 13px;
}
.gen__cancel-btn:hover {
  border-color: var(--text-primary, #ccc);
  color: var(--text-primary, #ccc);
}
```

- [ ] **Step 4: Verify TypeScript compiles**

Run: `cd /Users/rafael/Code/Flopsy && npx tsc --noEmit`
Expected: No errors

- [ ] **Step 5: Commit**

```bash
git add src/App.tsx src/components/GenerateView.tsx src/hooks/useGenerate.ts src/styles.css
git commit -m "feat: wire WebSocket generation with progress bar, preview, and cancel"
```

---

## Task 10: Create backend_mlx.py

**Files:**
- Create: `backend/flopsy/backend_mlx.py`
- Create: `backend/tests/test_backend_mlx.py`
- Modify: `backend/pyproject.toml`

Reference spec Section 4 for complete code.

- [ ] **Step 1: Add mflux optional dependency**

In `backend/pyproject.toml`, add optional dependency groups:

```toml
[project.optional-dependencies]
mlx = [
    "mflux>=0.9.0",
]
cuda = [
    "xformers>=0.0.25",
]
dev = [
    "pytest",
    "ruff",
]
```

- [ ] **Step 2: Write tests**

```python
# backend/tests/test_backend_mlx.py
"""Tests for MLX backend — availability check, quantization, routing."""

import pytest
from unittest.mock import patch, MagicMock


class TestIsAvailable:
    @patch("flopsy.backend_mlx.platform")
    def test_available_on_darwin_with_mflux(self, mock_platform):
        mock_platform.system.return_value = "Darwin"
        from flopsy.backend_mlx import is_available
        # This will return True only if mflux is actually installed
        # On CI without mflux, it returns False — that's correct
        result = is_available()
        assert isinstance(result, bool)

    @patch("flopsy.backend_mlx.platform")
    def test_not_available_on_linux(self, mock_platform):
        mock_platform.system.return_value = "Linux"
        # Force reimport to pick up patched platform
        import importlib
        import flopsy.backend_mlx as mod
        importlib.reload(mod)
        assert mod.is_available() is False


class TestModelMap:
    def test_mflux_model_map_has_flux_schnell(self):
        from flopsy.backend_mlx import MFLUX_MODEL_MAP
        assert "black-forest-labs/FLUX.1-schnell" in MFLUX_MODEL_MAP

    def test_mflux_model_map_has_flux_dev(self):
        from flopsy.backend_mlx import MFLUX_MODEL_MAP
        assert "black-forest-labs/FLUX.1-dev" in MFLUX_MODEL_MAP

    def test_sd_models_not_in_map(self):
        from flopsy.backend_mlx import MFLUX_MODEL_MAP
        assert "runwayml/stable-diffusion-v1-5" not in MFLUX_MODEL_MAP
        assert "stabilityai/stable-diffusion-xl-base-1.0" not in MFLUX_MODEL_MAP


class TestChooseQuantization:
    def test_no_quantization_when_plenty_of_memory(self):
        from flopsy.backend_mlx import choose_quantization
        with patch("flopsy.backend_mlx.psutil") as mock_psutil:
            mock_psutil.virtual_memory.return_value = MagicMock(
                available=40 * 1024 * 1024 * 1024)  # 40 GB available
            assert choose_quantization(22500) is None

    def test_8bit_when_moderate_memory(self):
        from flopsy.backend_mlx import choose_quantization
        with patch("flopsy.backend_mlx.psutil") as mock_psutil:
            mock_psutil.virtual_memory.return_value = MagicMock(
                available=18 * 1024 * 1024 * 1024)  # 18 GB available
            assert choose_quantization(22500) == 8

    def test_4bit_when_low_memory(self):
        from flopsy.backend_mlx import choose_quantization
        with patch("flopsy.backend_mlx.psutil") as mock_psutil:
            mock_psutil.virtual_memory.return_value = MagicMock(
                available=8 * 1024 * 1024 * 1024)  # 8 GB available
            assert choose_quantization(22500) == 4


class TestNoCfgModels:
    def test_schnell_is_no_cfg(self):
        from flopsy.backend_mlx import NO_CFG_MODELS
        assert "schnell" in NO_CFG_MODELS

    def test_dev_is_not_no_cfg(self):
        from flopsy.backend_mlx import NO_CFG_MODELS
        assert "dev" not in NO_CFG_MODELS
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/test_backend_mlx.py -v`
Expected: FAIL — module doesn't exist

- [ ] **Step 4: Create backend_mlx.py**

Reference spec Section 4 for complete code. Key elements:

```python
# backend/flopsy/backend_mlx.py
"""
MLX-native inference backend for FLUX/DiT models on Apple Silicon.
Uses mflux library. Only imported on macOS when mflux is installed.
"""

from __future__ import annotations
import gc, time, logging, platform
from dataclasses import dataclass

import psutil

logger = logging.getLogger(__name__)


def is_available() -> bool:
    try:
        import mflux  # noqa: F401
        return platform.system() == "Darwin"
    except ImportError:
        return False


MFLUX_MODEL_MAP = {
    "black-forest-labs/FLUX.1-schnell": "schnell",
    "black-forest-labs/FLUX.1-dev": "dev",
}

NO_CFG_MODELS = {"schnell"}

MODEL_SIZES_MB = {
    "schnell": 22500,
    "dev": 22500,
}


@dataclass
class MLXState:
    model: object
    model_id: str
    mflux_name: str
    quantize: int | None


def choose_quantization(model_size_mb: int) -> int | None:
    available_mb = psutil.virtual_memory().available // (1024 * 1024)
    usable = available_mb - 2000
    if usable >= model_size_mb * 1.3:
        return None
    elif usable >= model_size_mb * 0.6:
        return 8
    else:
        return 4


def load_model(model_id: str, quantize: int | None = None) -> MLXState:
    from mflux import Flux1

    mflux_name = MFLUX_MODEL_MAP.get(model_id)
    if not mflux_name:
        raise ValueError(f"Model {model_id} not supported by MLX backend. "
                         f"Supported: {list(MFLUX_MODEL_MAP.keys())}")

    q_label = f" (q{quantize})" if quantize else ""
    logger.info(f"Loading {model_id} via mflux as '{mflux_name}'{q_label}")

    model = Flux1.from_name(mflux_name, quantize=quantize)

    return MLXState(model=model, model_id=model_id,
                    mflux_name=mflux_name, quantize=quantize)


def generate(
    state: MLXState,
    prompt: str,
    width: int,
    height: int,
    steps: int,
    seed: int,
    guidance_scale: float = 3.5,
    step_callback=None,
):
    """Returns (PIL.Image, BackendMetrics)."""
    from mflux import Config
    from flopsy.engine import BackendMetrics

    config = Config(num_inference_steps=steps, height=height, width=width)

    generate_kwargs = {"prompt": prompt, "seed": seed, "config": config}

    if state.mflux_name not in NO_CFG_MODELS:
        generate_kwargs["guidance_scale"] = guidance_scale

    start = time.perf_counter()
    image = state.model.generate_image(**generate_kwargs)
    elapsed = time.perf_counter() - start

    peak_mem = 0
    try:
        import mlx.core as mx
        peak_mem = mx.metal.get_peak_memory() // (1024 * 1024)
    except (AttributeError, ImportError):
        pass

    q_suffix = f"-q{state.quantize}" if state.quantize else ""
    metrics = BackendMetrics(
        time_seconds=round(elapsed, 2),
        iterations_per_second=round(steps / elapsed, 2) if elapsed > 0 else 0,
        peak_memory_mb=peak_mem,
        backend_name=f"mflux{q_suffix}",
    )
    return image, metrics


def unload(state: MLXState | None) -> None:
    if state is not None:
        del state.model
    gc.collect()
    try:
        import mlx.core as mx
        mx.metal.clear_cache()
    except (AttributeError, ImportError):
        pass
    logger.info("MLX model unloaded")
```

- [ ] **Step 5: Verify mflux API and install**

Before installing, check the mflux constructor API — the spec uses `Flux1.from_name(mflux_name, quantize=quantize)` but earlier research showed `Flux1(model_config=ModelConfig.schnell(), quantize=8)`. Run:

```bash
cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pip install "mflux>=0.9.0"
.venv/bin/python -c "from mflux import Flux1; help(Flux1.__init__)" 2>&1 | head -20
```

Adjust `load_model()` in `backend_mlx.py` to match the actual constructor. If it uses `ModelConfig`, update accordingly:

```python
from mflux import Flux1, ModelConfig
config_map = {
    "schnell": ModelConfig.schnell,
    "dev": ModelConfig.dev,
}
model = Flux1(model_config=config_map[mflux_name](), quantize=quantize)
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/test_backend_mlx.py -v`
Expected: All pass

- [ ] **Step 7: Commit**

```bash
git add backend/flopsy/backend_mlx.py backend/tests/test_backend_mlx.py backend/pyproject.toml
git commit -m "feat: add MLX backend wrapping mflux for FLUX models on Apple Silicon"
```

---

## Task 11: Wire MLX Dispatch in engine.py

**Files:**
- Modify: `backend/flopsy/engine.py`
- Modify: `backend/tests/test_engine.py`

Engine's `_use_mlx()` was stubbed in Task 5. Now wire it to the real `backend_mlx.py`. The `load_model()` method should try MLX first, fall back to Diffusers on failure.

- [ ] **Step 1: Add integration test for MLX dispatch**

```python
# Add to backend/tests/test_engine.py

class TestMLXDispatch:
    @patch("flopsy.engine.backend_mlx_available", True)
    def test_use_mlx_true_for_flux_on_mps(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._use_mlx("black-forest-labs/FLUX.1-schnell") is True

    @patch("flopsy.engine.backend_mlx_available", True)
    def test_use_mlx_false_for_sd_on_mps(self, mps_profile):
        engine = InferenceEngine(profile=mps_profile)
        assert engine._use_mlx("runwayml/stable-diffusion-v1-5") is False

    @patch("flopsy.engine.backend_mlx_available", True)
    def test_use_mlx_false_for_flux_on_cuda(self, cuda_profile):
        engine = InferenceEngine(profile=cuda_profile)
        assert engine._use_mlx("black-forest-labs/FLUX.1-schnell") is False
```

- [ ] **Step 2: Verify `_use_mlx()` in engine.py uses real backend_mlx**

Ensure `engine.py` has the correct import guard at module level:

```python
try:
    from flopsy import backend_mlx
    backend_mlx_available = backend_mlx.is_available()
except ImportError:
    backend_mlx_available = False
```

And `_use_mlx()` checks `backend_mlx_available` and then `MFLUX_MODEL_MAP`.

- [ ] **Step 3: Verify load_model() MLX→Diffusers fallback**

In `engine.py` `load_model()`, ensure the MLX path catches exceptions and falls back:

```python
if self._use_mlx(model_id):
    try:
        from flopsy import backend_mlx
        mflux_name = backend_mlx.MFLUX_MODEL_MAP.get(model_id, "")
        model_size = backend_mlx.MODEL_SIZES_MB.get(mflux_name, 22500)
        quantize = backend_mlx.choose_quantization(model_size_mb=model_size)
        self._mlx_state = backend_mlx.load_model(model_id, quantize=quantize)
        self._active_backend = "mlx"
    except Exception as e:
        logger.warning(f"MLX backend failed for {model_id}, "
                       f"falling back to Diffusers: {e}")
        fallback_used = True
```

- [ ] **Step 4: Run tests**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/test_engine.py -v`
Expected: All pass

- [ ] **Step 5: Commit**

```bash
git add backend/flopsy/engine.py backend/tests/test_engine.py
git commit -m "feat: wire MLX dispatch in engine with Diffusers fallback"
```

---

## Task 12: Featured Models pipeline_type + MLX Badge

**Files:**
- Modify: `backend/flopsy/sources.py:121-295`
- Modify: `src/components/ModelBrowser.tsx`
- Modify: `src/styles.css`

Set `pipeline_type` correctly on all FEATURED_MODELS so the engine can detect FLUX models pre-load. Then show an MLX badge on FLUX model cards in the frontend.

- [ ] **Step 1: Verify current pipeline_type values**

Check what `PipelineType` enum exists in `sources.py` (lines 49-53) and whether FEATURED_MODELS entries use it. The `RemoteModel` dataclass has `pipeline_type: PipelineType = PipelineType.TEXT2IMG` — this is a different enum than what the engine uses ("sd", "sdxl", "flux" strings). We need to either:
- (a) Add a string `pipeline_arch` field to RemoteModel ("sd", "sdxl", "sd3", "flux")
- (b) Reuse the existing `PipelineType` enum but add arch info

Option (a) is cleaner — `pipeline_type` stays as TEXT2IMG/IMG2IMG (what it does), and `pipeline_arch` is the model architecture (what it is). But the spec uses the field name `pipeline_type` for both. Let's add a new string field `arch` to avoid ambiguity:

Add to `RemoteModel` dataclass (around line 88):
```python
    arch: str = "sd"  # "sd", "sdxl", "sd3", "flux" — used for backend routing
```

- [ ] **Step 2: Set arch on all FEATURED_MODELS**

Update each entry in FEATURED_MODELS (lines 121-295):

| Model | arch value |
|-------|-----------|
| Stable Diffusion 1.5 | `"sd"` |
| DreamShaper 8 | `"sd"` |
| Anything V3 | `"sd"` |
| Stable Diffusion XL | `"sdxl"` |
| RealVisXL V4 | `"sdxl"` |
| Mobius | `"sdxl"` |
| Juggernaut XL v9 | `"sdxl"` |
| FLUX.1 Schnell | `"flux"` |
| FLUX.1 Dev | `"flux"` |
| SD 3.5 Large | `"sd3"` |
| SD 3.5 Medium | `"sd3"` |

- [ ] **Step 3: Update engine._detect_pipeline_type to check arch**

In the featured models check:
```python
for fm in FEATURED_MODELS:
    if fm.id == model_id:
        return fm.arch
```

- [ ] **Step 4: Add arch to API response and TypeScript types**

In `server.py` `RemoteModelResponse`, add:
```python
arch: str = "sd"
```

In `_model_to_response()`, pass `arch=m.arch`.

In `src/lib/api.ts` `RemoteModelInfo`, add:
```typescript
arch: string;
```

- [ ] **Step 5: Add MLX badge to ModelBrowser.tsx**

In the model list item rendering, after existing badges:

```tsx
{model.arch === "flux" && (
  <span className="mbrowser__badge mbrowser__badge--mlx">MLX</span>
)}
```

CSS:
```css
.mbrowser__badge--mlx {
  background: linear-gradient(135deg, #6366f1, #8b5cf6);
  color: white;
  font-weight: 600;
  font-size: 10px;
  padding: 2px 6px;
  border-radius: 4px;
}
```

- [ ] **Step 6: Verify TypeScript compiles and backend starts**

Run: `cd /Users/rafael/Code/Flopsy && npx tsc --noEmit`
Run: `lsof -ti:18423 | xargs kill -9 2>/dev/null; sleep 1; /Users/rafael/Code/Flopsy/backend/.venv/bin/flopsy-backend &`
Then: `sleep 3 && curl -s http://127.0.0.1:18423/api/sources/featured | python3 -c "import sys,json; [print(f'{m[\"name\"]}: {m[\"arch\"]}') for m in json.load(sys.stdin)]"`
Expected: Each model shows its correct arch value.

- [ ] **Step 7: Commit**

```bash
git add backend/flopsy/sources.py backend/flopsy/server.py backend/flopsy/engine.py src/lib/api.ts src/components/ModelBrowser.tsx src/styles.css
git commit -m "feat: add model arch metadata and MLX badge on FLUX model cards"
```

---

## Task 13: TAESD Live Preview (Diffusers Path)

**Files:**
- Modify: `backend/flopsy/backend_diffusers.py`
- Modify: `backend/tests/test_backend_diffusers.py`

Load a Tiny AutoEncoder (TAESD) alongside the main model and use it to decode intermediate latents into preview images during generation. This only applies to the Diffusers backend — the MLX backend sends step-count progress only.

- [ ] **Step 1: Write tests for TAESD loading**

```python
# Add to backend/tests/test_backend_diffusers.py

class TestTAESD:
    def test_taesd_model_selection(self):
        """Correct TAESD variant for each pipeline type."""
        from flopsy.backend_diffusers import _get_taesd_model_id
        assert _get_taesd_model_id("sd") == "madebyollin/taesd"
        assert _get_taesd_model_id("sdxl") == "madebyollin/taesdxl"
        assert _get_taesd_model_id("flux") is None  # No TAESD for FLUX
        assert _get_taesd_model_id("sd3") is None   # No TAESD for SD3
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/test_backend_diffusers.py -v -k "TAESD"`
Expected: FAIL

- [ ] **Step 3: Add TAESD support to backend_diffusers.py**

Add a module-level variable to hold the TAESD model:

```python
_taesd = None
_taesd_pipeline_type = None


def _get_taesd_model_id(pipeline_type: str) -> str | None:
    """Return the TAESD model ID for a given pipeline type, or None if unsupported."""
    return {
        "sd": "madebyollin/taesd",
        "sdxl": "madebyollin/taesdxl",
    }.get(pipeline_type)


def _load_taesd(pipeline_type: str, dtype, device: str):
    """Load Tiny AutoEncoder for preview decoding."""
    global _taesd, _taesd_pipeline_type

    taesd_id = _get_taesd_model_id(pipeline_type)
    if not taesd_id:
        _taesd = None
        _taesd_pipeline_type = None
        return

    if _taesd_pipeline_type == pipeline_type and _taesd is not None:
        return  # Already loaded

    try:
        from diffusers import AutoencoderTiny
        _taesd = AutoencoderTiny.from_pretrained(taesd_id, torch_dtype=dtype)
        _taesd = _taesd.to(device)
        _taesd_pipeline_type = pipeline_type
        logger.info(f"TAESD loaded: {taesd_id}")
    except Exception as e:
        logger.warning(f"TAESD load failed (non-fatal): {e}")
        _taesd = None
        _taesd_pipeline_type = None
```

Call `_load_taesd(pipeline_type, dtype, device)` at the end of `load_model()`.

- [ ] **Step 4: Wire TAESD decode into step callback**

Update the step callback in `generate()` to decode latents with TAESD:

```python
    if step_callback:
        def _cb(pipe, step_index, timestep, callback_kwargs):
            preview_image = None
            if _taesd is not None:
                try:
                    import torch
                    latents = callback_kwargs.get("latents")
                    if latents is not None:
                        with torch.no_grad():
                            decoded = _taesd.decode(latents).sample
                            decoded = (decoded / 2 + 0.5).clamp(0, 1)
                            # Convert to PIL and resize to ~256px
                            from torchvision.transforms.functional import to_pil_image
                            preview_image = to_pil_image(decoded[0])
                            max_dim = max(preview_image.size)
                            if max_dim > 256:
                                scale = 256 / max_dim
                                preview_image = preview_image.resize(
                                    (int(preview_image.width * scale),
                                     int(preview_image.height * scale)),
                                )
                except Exception:
                    pass  # Preview failure is never fatal

            step_callback(step_index, steps, preview_image)
            return callback_kwargs
        pipe_kwargs["callback_on_step_end"] = _cb
        pipe_kwargs["callback_on_step_end_tensor_inputs"] = ["latents"]
```

- [ ] **Step 5: Update unload to clear TAESD**

In `unload()`, add:

```python
    global _taesd, _taesd_pipeline_type
    _taesd = None
    _taesd_pipeline_type = None
```

- [ ] **Step 6: Run tests**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/test_backend_diffusers.py -v`
Expected: All pass

- [ ] **Step 7: Verify backend starts**

Run: `lsof -ti:18423 | xargs kill -9 2>/dev/null; sleep 1; /Users/rafael/Code/Flopsy/backend/.venv/bin/flopsy-backend &`
Then: `sleep 3 && curl -s http://127.0.0.1:18423/api/health`
Expected: `{"status":"ok","version":"0.1.0"}`

- [ ] **Step 8: Commit**

```bash
git add backend/flopsy/backend_diffusers.py backend/tests/test_backend_diffusers.py
git commit -m "feat: add TAESD live preview decoding during Diffusers generation"
```

---

## Note: Model Browser UX (Spec Section 12) — Already Implemented

Spec Section 12 (preview proxy, thumbnails, simplified detail panel, SD 1.5 download fix, precomputed variants) was implemented in the Models Tab V2 session before this plan was written. The code already exists in `server.py` (lines 442-482), `ModelBrowser.tsx`, and `sources.py`. No tasks needed for these items.

---

## Task 14: End-to-End Verification

**Files:** None (verification only)

- [ ] **Step 1: Run all backend tests**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/pytest tests/ -v`
Expected: All pass

- [ ] **Step 2: Run ruff**

Run: `cd /Users/rafael/Code/Flopsy/backend && .venv/bin/ruff check .`
Expected: No errors

- [ ] **Step 3: Run TypeScript check**

Run: `cd /Users/rafael/Code/Flopsy && npx tsc --noEmit`
Expected: No errors

- [ ] **Step 4: Start backend and verify health**

Run: `lsof -ti:18423 | xargs kill -9 2>/dev/null; sleep 1; /Users/rafael/Code/Flopsy/backend/.venv/bin/flopsy-backend &`
Then: `sleep 3 && curl -s http://127.0.0.1:18423/api/health`
Expected: `{"status":"ok","version":"0.1.0"}`

- [ ] **Step 5: Verify featured models have arch field**

Run: `curl -s http://127.0.0.1:18423/api/sources/featured | python3 -c "import sys,json; [print(f'{m[\"name\"]}: arch={m.get(\"arch\",\"MISSING\")}') for m in json.load(sys.stdin)]"`
Expected: Each model shows correct arch value

- [ ] **Step 6: Verify REST generation still works**

Run: `curl -s -X POST http://127.0.0.1:18423/api/generate -H "Content-Type: application/json" -d '{"model_id":"Lykon/dreamshaper-8","prompt":"a rabbit","width":256,"height":256,"steps":2}' | python3 -c "import sys,json; d=json.load(sys.stdin); print(f'gallery_id={d[\"gallery_id\"]}, it/s={d.get(\"iterations_per_second\",\"MISSING\")}, backend={d.get(\"backend_name\",\"MISSING\")}')" `
Expected: Shows gallery_id, iterations_per_second, and backend_name fields

- [ ] **Step 7: Verify WebSocket endpoint exists**

Run: `python3 -c "
import asyncio, websockets, json
async def test():
    async with websockets.connect('ws://127.0.0.1:18423/ws/generate') as ws:
        await ws.send(json.dumps({'model_id':'test','prompt':'test','width':256,'height':256,'steps':1}))
        msg = json.loads(await ws.recv())
        print(f'type={msg[\"type\"]}')
asyncio.run(test())
"`
Expected: `type=started` or `type=error` (either confirms the endpoint is responding)

- [ ] **Step 8: Final commit with all remaining changes**

```bash
git status
# If any unstaged files from verification fixes:
git add -A
git commit -m "chore: end-to-end verification pass"
```
