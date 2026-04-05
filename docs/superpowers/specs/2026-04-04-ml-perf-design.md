# ML Inference Performance + Models Tab — Build Spec

**Date:** 2026-04-04
**Status:** Ready to build
**Scope:** Dual-backend inference engine (MLX + Diffusers), WebSocket live preview, performance metrics, model browser UX improvements

---

## 1. File Structure

```
backend/flopsy/
├── engine.py              # Orchestrator — routing, gallery, metrics
├── backend_mlx.py         # mflux wrapper — FLUX/DiT on Apple Silicon
├── backend_diffusers.py   # Diffusers wrapper — SD/SDXL/SD3/FLUX on CUDA, MPS fallback
├── hardware.py            # Hardware detection (with MPS VRAM fix)
├── server.py              # FastAPI routes + WebSocket endpoint
└── sources.py             # Model sources, featured models, download manager
```

No ABC or protocol between backends. The engine holds state for whichever backend is active and calls it directly. mflux and Diffusers have genuinely different APIs — forcing a shared interface adds adapter code with no value.

---

## 2. Shared Types (`engine.py`)

```python
from dataclasses import dataclass
from typing import Callable, Optional
from PIL import Image

@dataclass
class BackendMetrics:
    time_seconds: float
    iterations_per_second: float
    peak_memory_mb: int
    backend_name: str  # "mflux", "mflux-q4", "mflux-q8", "diffusers-cuda", "diffusers-mps"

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

# Step callback: (current_step, total_steps, optional_preview_image) → None
StepCallback = Callable[[int, int, Optional[Image.Image]], None]
```

---

## 3. Model Routing (`engine.py`)

Auto-dispatch. User never picks a backend.

```
Is this Apple Silicon?
  AND is the model in MFLUX_MODEL_MAP?
  AND is mflux installed?

  YES → backend_mlx.py (mflux)
  NO  → backend_diffusers.py (Diffusers)

NVIDIA/CUDA → always backend_diffusers.py
CPU fallback → always backend_diffusers.py
```

### Dispatch method

```python
def _use_mlx(self, model_id: str) -> bool:
    if self._device != "mps":
        return False
    try:
        from flopsy.backend_mlx import is_available, MFLUX_MODEL_MAP
        if not is_available():
            return False
        pipeline_type = self._detect_pipeline_type(model_id)
        if pipeline_type == "flux" and model_id not in MFLUX_MODEL_MAP:
            logger.warning(
                f"FLUX model {model_id} not in MLX model map — using Diffusers. "
                f"Consider adding it to MFLUX_MODEL_MAP."
            )
        return pipeline_type == "flux" and model_id in MFLUX_MODEL_MAP
    except ImportError:
        return False
```

### Pipeline type detection (pre-load)

```python
def _detect_pipeline_type(self, model_id: str) -> str:
    # 1. Check featured models registry
    for fm in FEATURED_MODELS:
        if fm.id == model_id:
            return fm.pipeline_type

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

    # 3. Heuristic from model ID (use word boundaries to avoid false matches
    #    like "pixel" → "xl" or "relaxed" → "xl")
    mid = model_id.lower()
    if "flux" in mid: return "flux"
    if "sdxl" in mid or mid.endswith("-xl") or "/xl-" in mid or "-xl-" in mid: return "sdxl"
    if "sd3" in mid or "stable-diffusion-3" in mid: return "sd3"
    return "sd"
```

---

## 4. MLX Backend — `backend_mlx.py`

Wraps the `mflux` library. Covers FLUX.1, FLUX.2, Z-Image-Turbo, FIBO, Qwen Image on Apple Silicon. Does NOT cover SD 1.5/SDXL — those stay on Diffusers.

```python
"""
MLX-native inference backend for FLUX/DiT models on Apple Silicon.
Uses mflux library. Only imported on macOS when mflux is installed.
"""

from __future__ import annotations
import gc, time, logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


def is_available() -> bool:
    try:
        import mflux  # noqa: F401
        import platform
        return platform.system() == "Darwin"
    except ImportError:
        return False


# HuggingFace model ID → mflux model name
MFLUX_MODEL_MAP = {
    "black-forest-labs/FLUX.1-schnell": "schnell",
    "black-forest-labs/FLUX.1-dev": "dev",
    # Expand as mflux adds support and we verify each model
}

# Models where guidance_scale should be 0 (distilled, no CFG)
NO_CFG_MODELS = {"schnell"}

# Approximate fp16 model sizes in MB — used for quantization decisions.
# Conservative default (22500) for unknown models.
MODEL_SIZES_MB = {
    "schnell": 22500,
    "dev": 22500,
}


@dataclass
class MLXState:
    model: object          # Flux1 instance
    model_id: str
    mflux_name: str
    quantize: int | None   # None, 4, or 8


def choose_quantization(model_size_mb: int) -> int | None:
    """Pick quantization level based on currently available memory.

    Uses live psutil reading — not total RAM — so it accounts for
    Chrome, Slack, etc. eating memory at decision time.

    Reference sizes (fp16): FLUX.1 Dev ~22,500 MB, FLUX.1 Schnell ~22,500 MB.
    At 8-bit: ~11,000 MB. At 4-bit: ~6,000 MB.
    """
    import psutil
    available_mb = psutil.virtual_memory().available // (1024 * 1024)
    usable = available_mb - 2000  # Reserve 2 GB headroom for OS during load

    if usable >= model_size_mb * 1.3:
        return None   # Full precision with headroom
    elif usable >= model_size_mb * 0.6:
        return 8      # 8-bit (~50% memory reduction)
    else:
        return 4      # 4-bit (~75% memory reduction)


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
    from mflux import Config, InLoopCallback
    from flopsy.engine import BackendMetrics

    config = Config(num_inference_steps=steps, height=height, width=width)

    # Wire mflux step progress callback
    loop_callback = None
    if step_callback:
        def _mflux_step_cb(current_step: int, total_steps: int):
            step_callback(current_step, total_steps, None)
        loop_callback = InLoopCallback(callback=_mflux_step_cb)

    generate_kwargs = {"prompt": prompt, "seed": seed, "config": config}
    if loop_callback:
        generate_kwargs["step_callback"] = loop_callback

    # Wire guidance_scale for non-distilled models (Dev benefits from ~3.5)
    if state.mflux_name not in NO_CFG_MODELS:
        generate_kwargs["guidance_scale"] = guidance_scale
    # FLUX models don't use negative_prompt — silently dropped by engine

    start = time.perf_counter()
    image = state.model.generate_image(**generate_kwargs)
    elapsed = time.perf_counter() - start

    # Peak memory — mx.metal.get_peak_memory() may not exist in all MLX versions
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

---

## 5. Diffusers Backend — `backend_diffusers.py`

Existing engine.py pipeline logic extracted, plus all CUDA optimizations and MPS fixes.

```python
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
) -> DiffusersState:
    import torch
    from diffusers import AutoPipelineForText2Image

    pipeline = AutoPipelineForText2Image.from_pretrained(
        model_path,
        torch_dtype=dtype,
        safety_checker=None,
        requires_safety_checker=False,
        # + variant kwarg if detected from download
    )

    # --- Memory optimization tiers ---
    if device == "mps":
        # Apple Silicon unified memory: CPU offloading is pointless (shared memory).
        # Only enable slicing for very low-memory Macs.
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

    # --- Optimization order matters! Do NOT reorder. ---
    # 1. Attention backend must come before torch.compile (compile captures the graph)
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

    # Step 3: torch.compile (CUDA ONLY — after all other modifications)
    if device == "cuda":
        _try_compile(pipeline, device)

    # Step 4: Warmup pass (pays compilation cost at load time, not generation time)
    if device == "cuda":
        _warmup(pipeline, device, dtype)

    # Detect pipeline type from loaded class
    class_name = type(pipeline).__name__
    if "Flux" in class_name: pipeline_type = "flux"
    elif "XL" in class_name or "SDXL" in class_name: pipeline_type = "sdxl"
    elif "SD3" in class_name: pipeline_type = "sd3"

    return DiffusersState(pipeline=pipeline, model_id=model_id,
                          pipeline_type=pipeline_type, device=device)


def _apply_cuda_optimizations(pipeline) -> None:
    """CUDA-specific acceleration stack."""
    import torch

    # TF32 on Ampere+ (RTX 30xx, 40xx, 50xx)
    torch.backends.cuda.matmul.allow_tf32 = True
    torch.backends.cudnn.allow_tf32 = True

    # cuDNN benchmark auto-tuning
    torch.backends.cudnn.benchmark = True

    # The denoiser is called "unet" in SD/SDXL, "transformer" in SD3/FLUX.
    # All optimization code must check for both.
    denoiser = getattr(pipeline, 'unet', None) or getattr(pipeline, 'transformer', None)

    # Channels-last memory format for faster convolutions
    if denoiser:
        denoiser.to(memory_format=torch.channels_last)
    if hasattr(pipeline, 'vae'):
        pipeline.vae = pipeline.vae.to(memory_format=torch.channels_last)

    # xformers > SDPA > nothing
    try:
        pipeline.enable_xformers_memory_efficient_attention()
        logger.info("CUDA: xformers attention enabled")
    except (ImportError, ModuleNotFoundError):
        logger.info("CUDA: xformers not installed, trying SDPA")
        if denoiser:
            try:
                from diffusers.models.attention_processor import AttnProcessor2_0
                denoiser.set_attn_processor(AttnProcessor2_0())
                logger.info("CUDA: SDPA attention enabled (PyTorch 2.0+)")
            except Exception:
                logger.info("CUDA: no optimized attention available")
    except Exception as e:
        logger.info(f"CUDA: xformers failed ({e}), trying SDPA")
        if denoiser:
            try:
                from diffusers.models.attention_processor import AttnProcessor2_0
                denoiser.set_attn_processor(AttnProcessor2_0())
                logger.info("CUDA: SDPA attention enabled (PyTorch 2.0+)")
            except Exception:
                logger.info("CUDA: no optimized attention available")


def _apply_mps_optimizations(pipeline) -> None:
    """MPS-specific tweaks. Limited benefit — MLX is preferred for FLUX."""
    denoiser = getattr(pipeline, 'unet', None) or getattr(pipeline, 'transformer', None)
    if denoiser:
        try:
            from diffusers.models.attention_processor import AttnProcessor2_0
            denoiser.set_attn_processor(AttnProcessor2_0())
            logger.info("MPS: SDPA attention enabled")
        except Exception:
            pass


def _try_compile(pipeline, device: str) -> None:
    """torch.compile on UNet + VAE decode. CUDA ONLY.

    DO NOT apply on MPS — torch.compile on MPS causes silent hangs and
    incorrect outputs. Failures happen at runtime during the first compiled
    forward pass, not at compile time. A try/except will not save you.
    """
    import torch

    # Denoiser (UNet for SD/SDXL, Transformer for SD3/FLUX)
    denoiser_attr = 'unet' if hasattr(pipeline, 'unet') else 'transformer'
    denoiser = getattr(pipeline, denoiser_attr, None)
    if denoiser:
        try:
            compiled = torch.compile(denoiser, mode="reduce-overhead", fullgraph=False)
            setattr(pipeline, denoiser_attr, compiled)
            logger.info(f"torch.compile applied to {denoiser_attr} ({device})")
        except Exception as e:
            logger.warning(f"{denoiser_attr} torch.compile failed, using eager mode: {e}")

    # VAE decode (15-25% of total generation time)
    if hasattr(pipeline, 'vae'):
        try:
            pipeline.vae.decode = torch.compile(
                pipeline.vae.decode, mode="reduce-overhead")
            logger.info(f"torch.compile applied to VAE decode ({device})")
        except Exception as e:
            logger.warning(f"VAE torch.compile failed: {e}")


def _warmup(pipeline, device: str, dtype) -> None:
    """Run a 1-step 256x256 throwaway generation after torch.compile.

    This pays the Triton compilation cost at model load time (where a loading
    spinner is expected) instead of at first generation (where the user sees
    a progress bar stuck at step 0 for 30-60 seconds).
    """
    import torch

    try:
        logger.info("Running warmup pass (one-time torch.compile cost)...")
        gen_device = "cpu" if device == "mps" else device
        generator = torch.Generator(device=gen_device).manual_seed(0)
        pipeline(
            prompt="",
            num_inference_steps=1,
            width=256,
            height=256,
            generator=generator,
            output_type="latent",  # Warms denoiser only. VAE decode compile cost
                                   # (~5-10s) is paid on first real generation —
                                   # acceptable tradeoff vs doubling warmup time.
        )
        logger.info("Warmup complete")
    except Exception as e:
        logger.warning(f"Warmup failed (non-fatal): {e}")


def _apply_optimal_scheduler(pipeline) -> None:
    """Swap to DPM++ 2M Karras — better quality per step than default."""
    try:
        from diffusers import DPMSolverMultistepScheduler
        pipeline.scheduler = DPMSolverMultistepScheduler.from_config(
            pipeline.scheduler.config,
            algorithm_type="dpmsolver++",
            use_karras_sigmas=True,
        )
        logger.info("Scheduler: DPM++ 2M Karras")
    except Exception as e:
        logger.warning(f"Scheduler swap failed, keeping default: {e}")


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
```

---

## 6. Engine Orchestrator — `engine.py`

Dispatch layer. Knows which backend to use. Handles gallery saving, metrics, and MLX → Diffusers fallback.

```python
class InferenceEngine:
    def __init__(self, profile: SystemProfile | None = None,
                 models_dir: str | None = None, gallery_dir: str | None = None):
        self.profile = profile or detect_hardware()
        self.models_dir = Path(models_dir) if models_dir else Path.home() / ".flopsy" / "models"
        self.gallery_dir = Path(gallery_dir) if gallery_dir else Path.home() / ".flopsy" / "gallery"
        self.gallery_dir.mkdir(parents=True, exist_ok=True)

        # Backend state — only one loaded at a time
        self._mlx_state = None
        self._diff_state = None
        self._active_backend: str | None = None  # "mlx" or "diffusers"
        self._current_model_id: str | None = None

        self._device = self._resolve_device()
        self._dtype = self._resolve_dtype()

    def load_model(self, model_id: str, on_progress=None) -> dict:
        if self._current_model_id == model_id:
            return {"backend": self._active_backend, "status": "already_loaded"}

        self.unload()
        model_path = self._resolve_model_path(model_id)

        # Guard: verify model is actually downloaded before attempting load
        if not Path(model_path).exists():
            raise ValueError(
                f"Model {model_id} is not downloaded. "
                f"Expected at: {model_path}")

        fallback_used = False

        if self._use_mlx(model_id):
            # === MLX path (with Diffusers fallback on failure) ===
            try:
                from flopsy import backend_mlx

                mflux_name = backend_mlx.MFLUX_MODEL_MAP.get(model_id, "")
                model_size = backend_mlx.MODEL_SIZES_MB.get(mflux_name, 22500)
                quantize = backend_mlx.choose_quantization(model_size_mb=model_size)

                if on_progress:
                    q_label = f" (q{quantize})" if quantize else ""
                    on_progress({"stage": "loading",
                                 "message": f"Loading via MLX{q_label}..."})

                self._mlx_state = backend_mlx.load_model(model_id, quantize=quantize)
                self._active_backend = "mlx"
            except Exception as e:
                logger.warning(f"MLX backend failed for {model_id}, "
                               f"falling back to Diffusers: {e}")
                fallback_used = True

        if not self._use_mlx(model_id) or fallback_used:
            # === Diffusers path ===
            from flopsy import backend_diffusers

            pipeline_type = self._detect_pipeline_type(model_id)
            if on_progress:
                note = " (MLX failed)" if fallback_used else ""
                on_progress({"stage": "loading",
                             "message": f"Loading via Diffusers{note}..."})

            self._diff_state = backend_diffusers.load_model(
                model_id=model_id,
                model_path=model_path,
                device=self._device,
                dtype=self._dtype,
                vram_mb=self.profile.best_vram_mb,
                pipeline_type=pipeline_type,
            )
            self._active_backend = "diffusers"

        self._current_model_id = model_id
        return {"backend": self._active_backend, "status": "loaded"}

    def generate(self, request: GenerationRequest,
                 step_callback=None) -> GenerationResult:
        import torch

        if self._current_model_id != request.model_id:
            self.load_model(request.model_id)

        seed = request.seed if request.seed is not None else (
            torch.randint(0, 2**32 - 1, (1,)).item())

        if self._active_backend == "mlx":
            from flopsy import backend_mlx
            image, metrics = backend_mlx.generate(
                state=self._mlx_state,
                prompt=request.prompt,
                width=request.width,
                height=request.height,
                steps=request.steps,
                seed=seed,
                guidance_scale=request.guidance_scale,
                step_callback=step_callback,
            )
        else:
            from flopsy import backend_diffusers
            image, metrics = backend_diffusers.generate(
                state=self._diff_state,
                prompt=request.prompt,
                negative_prompt=request.negative_prompt,
                width=request.width,
                height=request.height,
                steps=request.steps,
                guidance_scale=request.guidance_scale,
                seed=seed,
                step_callback=step_callback,
            )

        gallery_id = self._save_to_gallery(image, request, seed, metrics)

        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        image_b64 = base64.b64encode(buffer.getvalue()).decode("utf-8")

        return GenerationResult(
            image_base64=image_b64, seed_used=seed,
            time_seconds=metrics.time_seconds, model_id=request.model_id,
            gallery_id=gallery_id,
            iterations_per_second=metrics.iterations_per_second,
            peak_memory_mb=metrics.peak_memory_mb,
            backend_name=metrics.backend_name,
        )

    def unload(self) -> None:
        if self._active_backend == "mlx" and self._mlx_state:
            from flopsy import backend_mlx
            backend_mlx.unload(self._mlx_state)
            self._mlx_state = None
        elif self._active_backend == "diffusers" and self._diff_state:
            from flopsy import backend_diffusers
            backend_diffusers.unload(self._diff_state)
            self._diff_state = None
        self._active_backend = None
        self._current_model_id = None

    # _resolve_device, _resolve_dtype, _resolve_model_path,
    # _detect_pipeline_type, _save_to_gallery — same as current engine.py
```

---

## 7. Hardware Detection Fix (`hardware.py`)

Fix Apple Silicon VRAM estimation. Current code reports 75% of system RAM as "VRAM" — wrong.

```python
def detect_mps() -> list[GPUInfo]:
    gpus = []
    try:
        import torch
        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            total_mem = psutil.virtual_memory().total // (1024 * 1024)
            # Apple Silicon unified memory: GPU can access ALL system memory.
            # Report total — the engine's memory tiers are tuned for unified memory.
            gpus.append(GPUInfo(
                name=f"Apple Silicon ({platform.processor() or 'M-series'})",
                vram_mb=total_mem,
                accelerator=Accelerator.MPS,
            ))
    except ImportError:
        pass
    return gpus
```

---

## 8. WebSocket Transport (`server.py`)

### Endpoint

```python
from fastapi import WebSocket, WebSocketDisconnect
import asyncio, threading

@app.websocket("/ws/generate")
async def ws_generate(websocket: WebSocket):
    await websocket.accept()

    try:
        data = await websocket.receive_json()
        req = GenerateRequest(**data)

        # Validation
        if req.width < 128 or req.width > 2048 or req.height < 128 or req.height > 2048:
            await websocket.send_json({"type": "error", "message": "Width/height must be 128-2048"})
            return
        if req.steps < 1 or req.steps > 150:
            await websocket.send_json({"type": "error", "message": "Steps must be 1-150"})
            return

        # Thread-safe cancel — works across async handler and thread pool executor.
        # Must be threading.Event, NOT asyncio.Event (asyncio.Event is not thread-safe).
        cancel_event = threading.Event()

        # Listener for cancel messages
        async def listen_for_commands():
            try:
                while True:
                    msg = await websocket.receive_json()
                    if msg.get("type") == "cancel":
                        cancel_event.set()
                        break
            except WebSocketDisconnect:
                cancel_event.set()

        listener_task = asyncio.create_task(listen_for_commands())

        # Queue-based async bridge for sending from sync thread.
        # Avoids call_soon_threadsafe/ensure_future which silently drops messages.
        loop = asyncio.get_running_loop()
        send_queue: asyncio.Queue = asyncio.Queue()

        async def sender():
            while True:
                payload = await send_queue.get()
                if payload is None:
                    break
                try:
                    await websocket.send_json(payload)
                except Exception:
                    break

        sender_task = asyncio.create_task(sender())

        # Step callback — runs in sync thread via run_in_executor
        def step_callback(current_step: int, total_steps: int, preview_image=None):
            if cancel_event.is_set():
                raise GenerationCancelled()

            payload = {
                "type": "step",
                "step": current_step,
                "total_steps": total_steps,
            }

            if preview_image is not None:
                import io, base64
                buf = io.BytesIO()
                preview_image.save(buf, format="JPEG", quality=50)
                payload["preview"] = base64.b64encode(buf.getvalue()).decode()

            loop.call_soon_threadsafe(send_queue.put_nowait, payload)

        async with inference_lock:
            gen_req = GenerationRequest(
                model_id=req.model_id, prompt=req.prompt,
                negative_prompt=req.negative_prompt,
                width=req.width, height=req.height,
                steps=req.steps, guidance_scale=req.guidance_scale,
                seed=req.seed,
            )

            await websocket.send_json({
                "type": "started",
                "model_id": req.model_id,
                "backend_name": engine._active_backend or "unknown",
            })

            try:
                result = await loop.run_in_executor(
                    None, lambda: engine.generate(gen_req, step_callback=step_callback))

                await websocket.send_json({
                    "type": "complete",
                    "gallery_id": result.gallery_id,
                    "image_url": f"/api/gallery/{result.gallery_id}/image",
                    "seed_used": result.seed_used,
                    "time_seconds": result.time_seconds,
                    "iterations_per_second": result.iterations_per_second,
                    "peak_memory_mb": result.peak_memory_mb,
                    "backend_name": result.backend_name,
                })
            except GenerationCancelled:
                await websocket.send_json({"type": "cancelled"})
            except Exception as e:
                await websocket.send_json({"type": "error", "message": str(e)})

    except WebSocketDisconnect:
        pass
    finally:
        # Clean up both tasks — must happen even on unexpected errors
        try:
            loop.call_soon_threadsafe(send_queue.put_nowait, None)
            listener_task.cancel()
            await sender_task  # Drain before closing
        except Exception:
            pass
        try:
            await websocket.close()
        except Exception:
            pass


class GenerationCancelled(Exception):
    pass
```

### Message Protocol

**Client → Server:**
```jsonc
{"type": "generate", "model_id": "...", "prompt": "...", "width": 512, ...}
{"type": "cancel"}
```

**Server → Client:**
```jsonc
{"type": "started", "model_id": "...", "backend_name": "mflux-q8"}
{"type": "step", "step": 5, "total_steps": 25}
{"type": "step", "step": 5, "total_steps": 25, "preview": "<base64 JPEG>"}  // Phase 5
{"type": "complete", "gallery_id": "...", "image_url": "/api/gallery/.../image",
 "seed_used": 42, "time_seconds": 4.2, "iterations_per_second": 5.95,
 "peak_memory_mb": 3200, "backend_name": "mflux-q8"}
{"type": "error", "message": "Out of memory"}
{"type": "cancelled"}
```

### Keep REST Endpoint

`POST /api/generate` stays for backward compat and `curl` testing. WebSocket is the primary UI path.

---

## 9. API Response Updates

```python
# server.py
class GenerateResponse(BaseModel):
    gallery_id: str
    image_url: str
    seed_used: int
    time_seconds: float
    model_id: str
    iterations_per_second: float   # NEW
    peak_memory_mb: int            # NEW
    backend_name: str              # NEW
```

```typescript
// api.ts
interface GenerateResult {
  gallery_id: string;
  image_url: string;
  seed_used: number;
  time_seconds: number;
  model_id: string;
  iterations_per_second: number;  // NEW
  peak_memory_mb: number;         // NEW
  backend_name: string;           // NEW
}
```

---

## 10. Frontend: `useGenerate` Hook

```typescript
// src/hooks/useGenerate.ts

type GenerationEvent =
  | { type: "started"; model_id: string; backend_name: string }
  | { type: "step"; step: number; total_steps: number; preview?: string }
  | { type: "complete"; gallery_id: string; image_url: string; seed_used: number;
      time_seconds: number; iterations_per_second: number; peak_memory_mb: number;
      backend_name: string }
  | { type: "error"; message: string }
  | { type: "cancelled" };

function useGenerate() {
  const wsRef = useRef<WebSocket | null>(null);
  const [status, setStatus] = useState<"idle" | "generating" | "error">("idle");
  const [progress, setProgress] = useState({ step: 0, total: 0 });
  const [preview, setPreview] = useState<string | null>(null);
  const [result, setResult] = useState<GenerateResult | null>(null);

  const generate = useCallback((params: GenerateParams) => {
    const ws = new WebSocket("ws://127.0.0.1:18423/ws/generate");
    wsRef.current = ws;

    ws.onopen = () => {
      setStatus("generating");
      setProgress({ step: 0, total: params.steps });
      setPreview(null);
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
          setStatus("error");
          ws.close();
          break;
        case "cancelled":
          setStatus("idle");
          ws.close();
          break;
      }
    };

    ws.onerror = () => setStatus("error");
  }, []);

  const cancel = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "cancel" }));
    }
  }, []);

  return { generate, cancel, status, progress, preview, result };
}
```

---

## 11. Frontend: Generation UI

### During generation

```
┌─────────────────────────────────────────┐
│  ████████████░░░░░░░░░░  Step 12/25     │
│  5.2 it/s · ⚡ MLX                      │
│              [ Cancel ]                 │
└─────────────────────────────────────────┘
```

Progress bar + step label from WebSocket `step` messages. Cancel button sends `{"type": "cancel"}`, greys out once clicked.

### After generation

```tsx
{result && (
  <div className="gen__metrics">
    <span className="gen__metric">{result.time_seconds}s</span>
    <span className="gen__metric">{result.iterations_per_second.toFixed(1)} it/s</span>
    {result.peak_memory_mb > 0 && (
      <span className="gen__metric">
        {(result.peak_memory_mb / 1024).toFixed(1)} GB peak
      </span>
    )}
    <span className="gen__metric gen__metric--backend">
      {result.backend_name.startsWith("mflux") ? "⚡ MLX" :
       result.backend_name.includes("cuda") ? "🟢 CUDA" :
       result.backend_name.includes("mps") ? "MPS" : result.backend_name}
    </span>
  </div>
)}
```

### MLX badge on model cards

```tsx
{model.pipeline_type === "flux" && (
  <span className="mbrowser__badge mbrowser__badge--mlx">⚡ MLX Accelerated</span>
)}
```

---

## 12. Model Browser UX Improvements

### 12a. Model Preview Images

The model browser is entirely text-based for an image generation app. Add preview thumbnails.

**Backend: Preview endpoint in `server.py`**

```python
@app.get("/api/models/preview")
async def get_model_preview(model_id: str = Query(...)):
    """Return preview image for a model. Serves cached file or proxies remote URL.

    Uses query parameter (not path parameter) because model IDs contain slashes
    (e.g., "runwayml/stable-diffusion-v1-5") which conflict with path routing.
    """
    # 1. Check local cache (~/.flopsy/cache/previews/)
    # 2. If model has preview_url, proxy it (SECURITY: see constraints below)
    # 3. Return placeholder
```

**Security constraints on preview proxy:**
- Only allow `https://` URLs (block `http://`, `file://`, etc.)
- Allowlist domains: `huggingface.co`, `image.civitai.com`, `cdn.civitai.com`
- Max response size: 2 MB
- Timeout: 5 seconds
- Don't follow redirects to non-allowlisted domains

**Performance:** Use a shared `aiohttp.ClientSession` (created at app startup, closed on shutdown). Limit concurrent preview fetches with `asyncio.Semaphore(3)` — reduced to `Semaphore(1)` during an active model download to avoid bandwidth contention.

**Backend: Populate `preview_url` on FEATURED_MODELS** — the field exists on `RemoteModel` but no featured model sets it. Use direct HuggingFace/Civitai raw URLs to sample images.

**Backend: Lazy-download previews** — don't bundle static image files. On first access, download the preview, cache in `~/.flopsy/cache/previews/`, and serve from cache on subsequent requests. Zero maintenance.

**Frontend: 64×64 thumbnails in model list**

```tsx
<button className="mbrowser__model-item" ...>
  <div className="mbrowser__model-item-row">
    <img
      className="mbrowser__model-thumb"
      src={`http://127.0.0.1:18423/api/models/preview?model_id=${encodeURIComponent(model.id)}`}
      alt=""
      loading="lazy"
    />
    <div className="mbrowser__model-item-content">
      {/* existing name, badges, description, meta */}
    </div>
  </div>
</button>
```

**Frontend: Hero image in detail panel**

```tsx
<div className="mbrowser__detail-hero">
  <img
    src={`http://127.0.0.1:18423/api/models/preview?model_id=${encodeURIComponent(detail.id)}`}
    alt={`${detail.name} sample output`}
    className="mbrowser__detail-hero-img"
  />
</div>
```

**Handle broken images with React state** (not inline `onError` that hides the element — that silently collapses layout):

```tsx
const [imgError, setImgError] = useState(false);
{imgError
  ? <div className="mbrowser__thumb-placeholder" />
  : <img ... onError={() => setImgError(true)} />}
```

**CSS:**
```css
.mbrowser__model-item-row { display: flex; gap: 12px; align-items: flex-start; }
.mbrowser__model-thumb { width: 64px; height: 64px; border-radius: 8px;
  object-fit: cover; flex-shrink: 0; background: var(--surface-2); }
.mbrowser__detail-hero { margin: 16px 0; border-radius: 12px; overflow: hidden;
  background: var(--surface-2); aspect-ratio: 16/9; max-height: 300px; }
.mbrowser__detail-hero-img { width: 100%; height: 100%; object-fit: cover; }
.mbrowser__thumb-placeholder { width: 64px; height: 64px; border-radius: 8px;
  background: var(--surface-2); flex-shrink: 0; }
```

### 12b. Simplified Detail Panel

Restructure into clear visual hierarchy:

```
┌─────────────────────────────────────────────┐
│ [×]                                         │
│ Model Name                                  │  ← h2
│ by Author                                   │  ← subtle
│ ┌─────────────────────────────────────────┐ │
│ │        [PREVIEW IMAGE]                  │ │
│ └─────────────────────────────────────────┘ │
│ Description text here...                    │
│ ┌─ Compatibility ────────────────────────┐  │
│ │  ✓ Runs great on your Mac             │  │  ← ONE line
│ └────────────────────────────────────────┘  │
│ ┌──────────────────────────────────────────┐│
│ │  [████ Download Stable Diffusion XL ████]││  ← big button
│ │         FP16 · 32.5 GB                  ││  ← subtitle (size only)
│ └──────────────────────────────────────────┘│
│ ▸ Details                                   │  ← collapsible
│ ▸ Download Options                          │  ← collapsible, if >1 variant
└─────────────────────────────────────────────┘
```

**Compatibility levels and thresholds:**

Compute `level` from the user's available VRAM and the model's recommended/minimum VRAM:

| Level | Condition | Display |
|-------|-----------|---------|
| `"full"` | available VRAM >= 2× recommended | ✓ Runs great on {deviceName} |
| `"compatible"` | available VRAM >= recommended | ⚡ Compatible with {deviceName} |
| `"tight"` | available VRAM >= minimum but < recommended | ⚠ Tight fit — may be slow on {deviceName} |
| `"incompatible"` | available VRAM < minimum | ⛔ Needs more VRAM than {deviceName} has |

```tsx
function getCompatLevel(availableVram: number, minVram: number, recVram: number): string {
  if (availableVram >= recVram * 2) return "full";
  if (availableVram >= recVram) return "compatible";
  if (availableVram >= minVram) return "tight";
  return "incompatible";
}

function CompatSummary({ level, deviceName }: ...) {
  switch (level) {
    case "full":       return <div>✓ Runs great on {deviceName}</div>;
    case "compatible": return <div>⚡ Compatible with {deviceName}</div>;
    case "tight":      return <div>⚠ Tight fit — may be slow on {deviceName}</div>;
    case "incompatible": return <div>⛔ Needs more VRAM than {deviceName} has</div>;
  }
}
```

**Download button subtitle:** Show size only. Don't estimate download time — a hardcoded speed assumption is wrong for most users. After the first download completes, measure actual throughput and store in `~/.flopsy/config.json` for future estimates.

**Move to collapsible Details:** repo ID, full VRAM table, tag pills. Keep in top-level: name, author, preview, description, compatibility one-liner, download button.

### 12c. Fix SD 1.5 Download Dead End

`Stable Diffusion 1.5` shows "No download options available" because `list_variants()` returns empty for its repo structure.

**Fix A — Precomputed variants for featured models:**

Add `precomputed_variants` to `RemoteModel`:
```python
precomputed_variants: list[dict] | None = None
```

Then in the SD 1.5 featured model entry:
```python
precomputed_variants=[
    {"key": "fp16_safetensors", "precision": "fp16", "format": "safetensors",
     "total_size_mb": 1720, "label": "Half precision — recommended", "is_recommended": True},
    {"key": "fp32_safetensors", "precision": "fp32", "format": "safetensors",
     "total_size_mb": 4100, "label": "Full precision", "is_recommended": False},
],
```

In `list_variants()`, check for precomputed variants first before scanning the repo.

**Fix B — Smarter variant detection:**

Improve `_classify_weight_file()` to recognize single-file pruned models:
```python
if "pruned-emaonly" in filename.lower():
    return ("fp16", "safetensors")
if "pruned" in filename.lower() and "emaonly" not in filename.lower():
    return ("fp32", "safetensors")
```

**Fix C — "Download Anyway" fallback:**

When variants come back empty, show a default download button instead of "No download options available":
```tsx
<>
  <p className="mbrowser__variant-note">
    Could not detect specific variants. The full model will be downloaded.
  </p>
  <button className="mbrowser__download-btn"
    onClick={() => handleDownload(detail, "default")}
    disabled={detail.compatibility === "incompatible"}>
    Download {detail.name}
  </button>
</>
```

**Implement all three.** A is the immediate fix for featured models, B makes detection smarter, C ensures there's never a dead end.

---

## 13. Featured Models Updates (`sources.py`)

Both `pipeline_type` and `precomputed_variants` are added to the same `RemoteModel` dataclass and `FEATURED_MODELS` list. Implement together to avoid merge conflicts.

**Add to `RemoteModel`:**
```python
pipeline_type: str = "sd"                        # "sd", "sdxl", "sd3", "flux"
precomputed_variants: list[dict] | None = None   # For models with non-standard repo layouts
```

**Featured models backend mapping:**

| Model | pipeline_type | Apple Silicon Backend | CUDA Backend |
|-------|--------------|----------------------|-------------|
| Stable Diffusion 1.5 | `sd` | Diffusers/MPS | Diffusers/CUDA |
| DreamShaper 8 | `sd` | Diffusers/MPS | Diffusers/CUDA |
| Anything V3 | `sd` | Diffusers/MPS | Diffusers/CUDA |
| Stable Diffusion XL | `sdxl` | Diffusers/MPS | Diffusers/CUDA |
| RealVisXL V4 | `sdxl` | Diffusers/MPS | Diffusers/CUDA |
| Mobius | `sdxl` | Diffusers/MPS | Diffusers/CUDA |
| Juggernaut XL v9 | `sdxl` | Diffusers/MPS | Diffusers/CUDA |
| **FLUX.1 Schnell** | `flux` | **mflux (MLX)** | Diffusers/CUDA |
| **FLUX.1 Dev** | `flux` | **mflux (MLX)** | Diffusers/CUDA |
| SD 3.5 Large | `sd3` | Diffusers/MPS | Diffusers/CUDA |
| SD 3.5 Medium | `sd3` | Diffusers/MPS | Diffusers/CUDA |

---

## 14. Dependencies

```toml
[project.optional-dependencies]
mlx = [
    "mflux>=0.9.0",
]
cuda = [
    "xformers>=0.0.25",
    "bitsandbytes>=0.43.0",
]
dev = [
    "pytest",
    "ruff",
]
```

Install: Apple Silicon `pip install -e ".[mlx]"` / NVIDIA `pip install -e ".[cuda]"` / Dev `pip install -e ".[dev]"`

Backends handle ImportError gracefully — if mflux isn't installed, `is_available()` returns False, dispatch skips it.

---

## 15. Scope Exclusions

1. **No img2img / inpainting** — text-to-image only. Separate spec later.
2. **No ControlNet / IP-Adapter** — conditioning pipelines are a different feature.
3. **No LoRA management** — LoRAs change the pipeline shape. Defer to V3.
4. **No model training / fine-tuning** — inference only.
5. **No DiffusionKit / ml-stable-diffusion** — dead projects.
6. **No ROCm-specific optimizations** — ROCm works via CUDA-compatible API but no specific tuning.
7. **No multi-GPU** — single device inference only.
8. **No batch generation** — one image at a time.
9. **No sidecar startup optimization** — deferred. Lazy imports partially address it.

---

## 16. Implementation Order

### Phase 1: Refactor Engine + Diffusers Optimizations
1. Create `backend_diffusers.py` — extract current engine.py pipeline logic
2. Add CUDA optimizations: TF32, cuDNN, channels-last, xformers/SDPA, DPM++ scheduler
3. Add torch.compile (CUDA only) with warmup pass
4. Add MPS fixes: `torch.mps.empty_cache`, skip CPU offloading on unified memory
5. Update `engine.py` to be dispatch layer, imports `backend_diffusers`
6. Add `BackendMetrics`, `iterations_per_second`, `peak_memory_mb`, `backend_name` to results
7. Update `GenerateResponse` in server.py + TypeScript interface in api.ts
8. Show metrics in frontend after generation

### Phase 2: WebSocket Transport
9. Add `/ws/generate` WebSocket endpoint in server.py
10. Implement message protocol with queue-based async bridge
11. Wire `step_callback` through `run_in_executor`
12. Create `useGenerate` hook in frontend
13. Add progress bar + cancel button during generation
14. Keep REST `POST /api/generate` for backward compat

### Phase 3: MLX Backend
15. Create `backend_mlx.py` wrapping mflux Python API
16. Add `_use_mlx()` dispatch in engine.py with Diffusers fallback on failure
17. Add `MFLUX_MODEL_MAP` for HF ID → mflux name
18. Add `choose_quantization()` using live available memory
19. Wire InLoopCallback for step progress
20. Test FLUX.1 Schnell and Dev on Apple Silicon

### Phase 4: Model Browser UX
21. Add `pipeline_type` and `precomputed_variants` to `RemoteModel` / `FEATURED_MODELS`
22. Add preview proxy endpoint with domain allowlist
23. Add lazy-download preview caching
24. Frontend: thumbnails in model list, hero in detail panel, placeholder on error
25. Simplify detail panel hierarchy (compatibility one-liner, collapsible details)
26. Fix SD 1.5 download (precomputed variants + smarter detection + "Download Anyway" fallback)
27. Add "⚡ MLX Accelerated" badge on FLUX model cards

### Phase 5: TAESD Live Preview (Future)
28. Load TAESD alongside main model (SD 1.5: `madebyollin/taesd`, SDXL: `madebyollin/taesdxl`, SD3/FLUX: not available — step-count only)
29. In step callback, decode latents with TAESD, resize to ~256px, encode as JPEG
30. Send preview via WebSocket every 3 steps
31. Display live preview in frontend

---

## 17. Testing Checklist

### Phase 1: Diffusers Optimizations
- [ ] Loads SD 1.5 on CUDA with TF32 + xformers + torch.compile (UNet AND VAE decode) + warmup
- [ ] Loads SDXL on CUDA with channels-last + DPM++ scheduler
- [ ] Loads SD 1.5 on MPS *without* CPU offloading, *without* torch.compile
- [ ] `torch.mps.empty_cache()` called on MPS unload
- [ ] DPM++ 2M Karras applied for SD/SDXL but NOT for FLUX
- [ ] Optimization order: attention → scheduler → torch.compile → warmup
- [ ] VAE tiling enabled for resolutions > 768px
- [ ] xformers ImportError handled separately from runtime errors
- [ ] `GenerateResponse` includes new metrics fields
- [ ] Frontend shows metrics line after generation

### Phase 2: WebSocket
- [ ] `/ws/generate` accepts connection, receives request, sends step progress
- [ ] Cancel uses `threading.Event` (NOT `asyncio.Event`)
- [ ] Cancel stops generation mid-inference
- [ ] Async bridge uses `asyncio.Queue` + sender coroutine (not `call_soon_threadsafe/ensure_future`)
- [ ] Frontend `useGenerate` hook shows live progress bar
- [ ] REST `POST /api/generate` still works

### Phase 3: MLX Backend
- [ ] `is_available()` returns False when mflux not installed
- [ ] Loads FLUX.1 Schnell on Apple Silicon
- [ ] Loads FLUX.1 Dev with quantization on 16 GB Mac (should pick 4-bit)
- [ ] `choose_quantization()` uses `psutil.virtual_memory().available`, not total RAM
- [ ] `_use_mlx()` returns True for FLUX on Apple Silicon, False for SD/SDXL
- [ ] `_use_mlx()` returns False on CUDA regardless of model
- [ ] MLX failure falls back to Diffusers with warning log
- [ ] `mx.metal.get_peak_memory()` wrapped in try/except
- [ ] `mx.metal.clear_cache()` wrapped in try/except on unload
- [ ] InLoopCallback wired for step progress
- [ ] `guidance_scale` forwarded to mflux for Dev, not for Schnell
- [ ] FLUX model not in map logs a warning (not silent fallback)

### Phase 4: Model Browser
- [ ] All 11 featured models show thumbnail in list
- [ ] Preview proxy only allows HTTPS + allowlisted domains + max 2 MB + 5s timeout
- [ ] SD 1.5 has working download options (not "No download options available")
- [ ] Detail panel shows human-readable compatibility message
- [ ] Technical details behind collapsible by default
- [ ] Hero image shows in detail panel
- [ ] Broken images show placeholder (not hidden element)
- [ ] Download button shows size (no time estimate until throughput is measured)
- [ ] "Download Anyway" fallback when variants are empty
- [ ] "⚡ MLX Accelerated" badge on FLUX model cards

### General
- [ ] `ruff check .` passes
- [ ] `npm run build` passes (TypeScript strict mode)
- [ ] `pipeline_type` and `precomputed_variants` added to `sources.py` together
