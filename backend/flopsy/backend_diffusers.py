"""
Diffusers backend — pipeline loading, generation, and unloading.

Extracted from engine.py so the engine can dispatch to different backends
(Diffusers, MLX, etc.) without one monolithic class.

State is held in a DiffusersState dataclass, not in a class with self._pipeline.
Functions are module-level: load_model(), generate(), unload().
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    import torch
    from PIL import Image

from flopsy.engine import BackendMetrics
from flopsy.utils import release_device_memory

logger = logging.getLogger(__name__)

# DiT-based architectures that lack a UNet — skip scheduler swap, DeepCache, ToMe.
_DIT_TYPES = frozenset({"flux", "zimage"})


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

@dataclass
class DiffusersState:
    """Mutable state for a loaded Diffusers pipeline."""
    pipeline: object  # StableDiffusionPipeline | FluxPipeline | etc.
    model_id: str
    pipeline_type: str  # "sd" | "sdxl" | "sd3" | "flux" | "zimage"
    device: str         # "cuda" | "mps" | "cpu"
    deepcache_helper: object | None = None  # DeepCacheSDHelper instance
    tome_applied: bool = False               # Whether ToMe patch is active
    available_memory_mb: int = 0
    mps_memory_mode: str | None = None


# ---------------------------------------------------------------------------
# TAESD (Tiny AutoEncoder for preview decoding)
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Helpers (extracted from engine.py)
# ---------------------------------------------------------------------------

def _detect_variant(path: str) -> str | None:
    """Detect if a local model uses fp16 variant filenames."""
    p = Path(path)
    if not p.is_dir():
        return None
    if any(p.rglob("*.fp16.safetensors")) or any(p.rglob("*.fp16.bin")):
        return "fp16"
    return None


def _is_single_file_checkpoint(path: str) -> bool:
    """Check if path is a single-file checkpoint (Civitai style) vs diffusers pipeline."""
    p = Path(path)
    if not p.is_dir():
        return False
    has_pipeline_config = (p / "model_index.json").exists() or (p / "config.json").exists()
    has_safetensors = any(p.glob("*.safetensors"))
    return has_safetensors and not has_pipeline_config


def _load_single_file(checkpoint_dir: str, dtype: torch.dtype):
    """Load a single-file .safetensors checkpoint (Civitai models)."""
    from diffusers import StableDiffusionXLPipeline, StableDiffusionPipeline

    safetensors = list(Path(checkpoint_dir).glob("*.safetensors"))
    if not safetensors:
        raise ValueError(f"No .safetensors files found in {checkpoint_dir}")

    checkpoint = str(safetensors[0])
    logger.info(f"Loading single-file checkpoint: {checkpoint}")

    # Try SDXL first (most common on Civitai), fall back to SD 1.5
    try:
        return StableDiffusionXLPipeline.from_single_file(
            checkpoint, torch_dtype=dtype,
        )
    except Exception:
        logger.info("SDXL load failed, trying SD 1.5 pipeline")
        return StableDiffusionPipeline.from_single_file(
            checkpoint, torch_dtype=dtype,
        )


# ---------------------------------------------------------------------------
# Optimizations
# ---------------------------------------------------------------------------


def _apply_cuda_optimizations(pipeline) -> None:
    """
    CUDA-specific acceleration stack.

    Enables TF32, cuDNN benchmark, channels-last memory format,
    and the best available attention backend (xformers > SDPA > nothing).
    """
    import torch
    # TF32 for Ampere+ GPUs — huge speedup with negligible precision loss
    torch.backends.cuda.matmul.allow_tf32 = True
    torch.backends.cudnn.allow_tf32 = True
    torch.backends.cudnn.benchmark = True

    # Identify the denoiser — "unet" in SD/SDXL, "transformer" in SD3/FLUX
    denoiser = getattr(pipeline, 'unet', None) or getattr(pipeline, 'transformer', None)

    # Channels-last memory format for better GPU utilization
    if denoiser is not None:
        denoiser.to(memory_format=torch.channels_last)
    if hasattr(pipeline, 'vae') and pipeline.vae is not None:
        pipeline.vae.to(memory_format=torch.channels_last)

    # Attention backend: xformers first, fall back to SDPA (AttnProcessor2_0)
    try:
        pipeline.enable_xformers_memory_efficient_attention()
        logger.info("CUDA optimization: xformers attention enabled")
    except Exception:
        try:
            from diffusers.models.attention_processor import AttnProcessor2_0

            if denoiser is not None:
                denoiser.set_attn_processor(AttnProcessor2_0())
            logger.info("CUDA optimization: SDPA attention enabled (xformers unavailable)")
        except Exception:
            logger.info("CUDA optimization: no attention optimization available")

    logger.info("CUDA optimizations applied (TF32, cuDNN benchmark, channels-last)")


def _apply_mps_optimizations(pipeline) -> None:
    """
    MPS-specific optimizations.

    Do NOT set AttnProcessor2_0 (SDPA) here — it replaces the sliced-attention
    processor and on <32GB Macs the full attention matrix exceeds Metal buffer
    limits → hard crash.

    Instead, keep attention slicing but upcast attention AND softmax to float32.
    Without upcasting, float16 attention on MPS produces NaN → black images.
    SDPA handles this internally, but SlicedAttnProcessor needs explicit
    upcasting via both upcast_attention (Q·K^T in fp32) and upcast_softmax
    (softmax in fp32) to guard against intermittent NaN on MPS.
    """
    denoiser = getattr(pipeline, 'unet', None) or getattr(pipeline, 'transformer', None)
    if denoiser is not None:
        from diffusers.models.attention_processor import Attention
        for module in denoiser.modules():
            if isinstance(module, Attention):
                module.upcast_attention = True
                module.upcast_softmax = True
        logger.info("MPS optimization: attention slicing + fp32 upcast (SDPA skipped)")
    else:
        logger.info("MPS optimization: no denoiser found")


def _call_pipeline_method(pipeline, method_name: str) -> None:
    method = getattr(pipeline, method_name, None)
    if not callable(method):
        logger.debug("Pipeline has no %s method", method_name)
        return
    try:
        method()
    except Exception as e:
        logger.warning("Pipeline %s failed: %s", method_name, e)


def _select_mps_memory_mode(
    *,
    available_mb: int,
    pipeline_type: str,
    width: int,
    height: int,
) -> str:
    """Pick a crash-safe MPS memory mode for the requested generation size.

    safe: current conservative behavior. Used for low memory, large images, and
    most DiT models.
    balanced: removes VAE tiling but keeps attention and VAE slicing.
    fast: disables VAE tiling/slicing and attention slicing for small images on
    high-memory SD-family models.
    """
    pixels = width * height
    one_megapixel = 1024 * 1024

    if pipeline_type in _DIT_TYPES:
        if available_mb >= 48_000 and pixels <= one_megapixel:
            return "balanced"
        return "safe"

    if available_mb < 20_000:
        return "safe"
    if pixels > one_megapixel:
        return "safe"
    if available_mb < 32_000 or pixels >= one_megapixel:
        return "balanced"
    return "fast"


def _apply_mps_memory_mode(pipeline, mode: str) -> None:
    """Apply the selected MPS memory mode to a Diffusers pipeline."""
    if mode == "safe":
        _call_pipeline_method(pipeline, "enable_vae_tiling")
        _call_pipeline_method(pipeline, "enable_attention_slicing")
        _call_pipeline_method(pipeline, "enable_vae_slicing")
        logger.info("MPS memory mode: safe (VAE tiling + attention/VAE slicing)")
    elif mode == "balanced":
        _call_pipeline_method(pipeline, "disable_vae_tiling")
        _call_pipeline_method(pipeline, "enable_attention_slicing")
        _call_pipeline_method(pipeline, "enable_vae_slicing")
        logger.info("MPS memory mode: balanced (attention/VAE slicing, no VAE tiling)")
    elif mode == "fast":
        _call_pipeline_method(pipeline, "disable_vae_tiling")
        _call_pipeline_method(pipeline, "disable_attention_slicing")
        _call_pipeline_method(pipeline, "disable_vae_slicing")
        logger.info("MPS memory mode: fast (slicing disabled)")
    else:
        logger.warning("Unknown MPS memory mode '%s', falling back to safe", mode)
        _apply_mps_memory_mode(pipeline, "safe")


def _current_available_memory_mb(fallback_mb: int = 0) -> int:
    try:
        import psutil
        return psutil.virtual_memory().available // (1024 * 1024)
    except Exception:
        return fallback_mb


def _configure_mps_generation_memory(
    state: DiffusersState,
    *,
    width: int,
    height: int,
) -> None:
    """Adapt MPS memory settings before generation."""
    if state.device != "mps":
        return

    available_mb = _current_available_memory_mb(state.available_memory_mb)
    mode = _select_mps_memory_mode(
        available_mb=available_mb,
        pipeline_type=state.pipeline_type,
        width=width,
        height=height,
    )
    if mode == state.mps_memory_mode:
        return

    _apply_mps_memory_mode(state.pipeline, mode)
    _apply_mps_optimizations(state.pipeline)
    state.mps_memory_mode = mode


def _apply_optimal_scheduler(pipeline) -> None:
    """
    Swap scheduler to DPM++ 2M Karras for faster convergence.

    Skip for FLUX models (flow matching scheduler is baked in).
    Caller is responsible for the FLUX check — this function always swaps.
    """
    try:
        from diffusers import DPMSolverMultistepScheduler

        pipeline.scheduler = DPMSolverMultistepScheduler.from_config(
            pipeline.scheduler.config,
            algorithm_type="dpmsolver++",
            use_karras_sigmas=True,
        )
        logger.info("Scheduler swapped to DPM++ 2M Karras")
    except Exception:
        logger.warning("Failed to swap scheduler to DPM++ 2M Karras, keeping original")


def _try_compile(pipeline, device: str) -> None:
    """
    Apply torch.compile on the denoiser and VAE decode.

    CUDA ONLY — torch.compile on MPS causes silent hangs and incorrect outputs.
    Must be called AFTER all other pipeline modifications (attention, channels-last,
    scheduler) because compile captures the computation graph.
    """
    if device != "cuda":
        return
    import torch

    has_unet = hasattr(pipeline, 'unet') and getattr(pipeline, 'unet', None) is not None
    denoiser_attr = 'unet' if has_unet else 'transformer'
    denoiser = getattr(pipeline, denoiser_attr, None)

    # Compile denoiser
    if denoiser is not None:
        try:
            compiled = torch.compile(
                denoiser, mode="reduce-overhead", fullgraph=False,
            )
            setattr(pipeline, denoiser_attr, compiled)
            logger.info(f"torch.compile applied to {denoiser_attr}")
        except Exception:
            logger.warning(f"torch.compile failed on {denoiser_attr}, continuing without")

    # Compile VAE decode
    if hasattr(pipeline, 'vae') and pipeline.vae is not None:
        try:
            pipeline.vae.decode = torch.compile(
                pipeline.vae.decode, mode="reduce-overhead",
            )
            logger.info("torch.compile applied to VAE decode")
        except Exception:
            logger.warning("torch.compile failed on VAE decode, continuing without")


def _warmup(pipeline, device: str, dtype) -> None:
    """
    Run a 1-step 256x256 throwaway generation to trigger shader/kernel compilation.

    On CUDA: pays torch.compile cost at load time.
    On MPS: triggers Metal shader compilation, avoiding first-inference NaN.
    Uses output_type="latent" to skip VAE decode (warms denoiser only).
    """
    import torch
    try:
        gen_device = "cpu" if device == "mps" else device
        generator = torch.Generator(device=gen_device).manual_seed(0)
        pipeline(
            prompt="warmup",
            num_inference_steps=1,
            width=256,
            height=256,
            generator=generator,
            output_type="latent",
        )
        logger.info("Warmup pass complete")
    except Exception:
        logger.warning("Warmup pass failed (non-fatal)")


# ---------------------------------------------------------------------------
# LCM-LoRA — fast generation via adapter
# ---------------------------------------------------------------------------

LCM_LORA_MAP = {
    "sd": "latent-consistency/lcm-lora-sdv1-5",
    "sdxl": "latent-consistency/lcm-lora-sdxl",
    # No LCM-LoRA for SD3 or FLUX
}


def apply_lcm_mode(state: DiffusersState) -> DiffusersState:
    """Apply LCM-LoRA adapter to current pipeline for fast generation.

    Modifies the pipeline in-place:
    1. Loads LCM-LoRA weights
    2. Swaps scheduler to LCMScheduler

    After this, generate with steps=4-8, guidance_scale=0.0.
    Negative prompts have no effect in LCM mode.
    """
    from diffusers import LCMScheduler

    lora_id = LCM_LORA_MAP.get(state.pipeline_type)
    if not lora_id:
        raise ValueError(f"LCM-LoRA not available for pipeline type: {state.pipeline_type}")

    state.pipeline.load_lora_weights(lora_id)
    state.pipeline.scheduler = LCMScheduler.from_config(state.pipeline.scheduler.config)

    logger.info(f"LCM mode enabled ({lora_id})")
    return state


def remove_lcm_mode(state: DiffusersState) -> DiffusersState:
    """Remove LCM-LoRA and restore original scheduler."""
    state.pipeline.unload_lora_weights()
    _apply_optimal_scheduler(state.pipeline)  # Restore DPM++ 2M Karras
    logger.info("LCM mode disabled, scheduler restored")
    return state


# ---------------------------------------------------------------------------
# DeepCache — cross-step feature reuse
# ---------------------------------------------------------------------------

def _apply_deepcache(state: DiffusersState, cache_interval: int = 3) -> None:
    """Enable DeepCache for cross-step feature reuse.

    cache_interval=3 means: compute full UNet every 3rd step,
    reuse cached features for the 2 steps in between.
    Higher = faster but lower quality.

    Stores the helper on state.deepcache_helper.
    """
    try:
        from DeepCache import DeepCacheSDHelper
        helper = DeepCacheSDHelper(pipe=state.pipeline)
        helper.set_params(
            cache_interval=cache_interval,
            cache_branch_id=0,  # Shallowest branch — fastest, slight quality tradeoff
        )
        helper.enable()
        state.deepcache_helper = helper
        logger.info(f"DeepCache enabled (interval={cache_interval}, branch=0)")
    except ImportError:
        logger.info("DeepCache not installed, skipping (pip install DeepCache)")
    except Exception as e:
        logger.warning(f"DeepCache failed to enable: {e}")


def _disable_deepcache(state: DiffusersState) -> None:
    if state.deepcache_helper is not None:
        try:
            state.deepcache_helper.disable()
        except Exception:
            pass
        state.deepcache_helper = None


# ---------------------------------------------------------------------------
# Token Merging (ToMe) — intra-step token reduction
# ---------------------------------------------------------------------------

def _apply_tome(state: DiffusersState, ratio: float = 0.4) -> None:
    """Apply Token Merging to reduce attention computation.

    ratio=0.4 means 40% of tokens are merged. Conservative default.
    Works on SD 1.5 and SDXL. Does NOT work on FLUX (different attention arch).
    """
    if state.pipeline_type in _DIT_TYPES:
        logger.info("Token merging skipped (not compatible with DiT architectures)")
        return
    try:
        import tomesd
        tomesd.apply_patch(state.pipeline, ratio=ratio)
        state.tome_applied = True
        logger.info(f"Token merging enabled (ratio={ratio})")
    except ImportError:
        logger.info("tomesd not installed, skipping (pip install tomesd)")
    except Exception as e:
        logger.warning(f"Token merging failed: {e}")


def _remove_tome(state: DiffusersState) -> None:
    if state.tome_applied:
        try:
            import tomesd
            tomesd.remove_patch(state.pipeline)
        except Exception:
            pass
        state.tome_applied = False


# ---------------------------------------------------------------------------
# Core API
# ---------------------------------------------------------------------------

def load_model(
    model_id: str,
    model_path: str,
    device: str,
    dtype: torch.dtype,
    vram_mb: int,
    pipeline_type: str | None = None,
    is_single_file: bool | None = None,
    on_progress: Callable | None = None,
) -> DiffusersState:
    """
    Load a Diffusers pipeline with automatic memory optimizations.

    Args:
        model_id: The logical model identifier (e.g. "stabilityai/sdxl-base-1.0").
        model_path: Resolved filesystem path or HF repo ID.
        device: Target device ("cuda", "mps", "cpu").
        dtype: Torch dtype (torch.float16, torch.float32).
        vram_mb: Available VRAM for optimization decisions.
        pipeline_type: Override auto-detection ("sd", "sdxl", "sd3", "flux").
        is_single_file: Override auto-detection for single-file checkpoints.
        on_progress: Optional callback for load progress.

    Returns:
        DiffusersState with the loaded pipeline.
    """
    from diffusers import AutoPipelineForText2Image

    logger.info(f"Loading model: {model_path} on {device} ({dtype})")

    if on_progress:
        on_progress({"stage": "loading", "message": f"Loading {model_id}..."})

    # Determine if this is a single-file checkpoint
    if is_single_file is None:
        is_single_file = _is_single_file_checkpoint(model_path)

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

    # Apply memory optimizations based on available VRAM/RAM.
    # vram_mb is live available memory (psutil) on MPS, dedicated VRAM on CUDA.
    logger.info(f"Memory optimization: {vram_mb} MB available on {device}")

    initial_mps_memory_mode = None
    if device == "mps":
        # Unified memory — CPU offloading is pointless (same RAM pool).
        # Load in safe mode. Per-generation settings are relaxed only when
        # live memory, architecture, and requested resolution make it safe.
        pipeline = pipeline.to(device)
        initial_mps_memory_mode = "safe"
        _apply_mps_memory_mode(pipeline, initial_mps_memory_mode)
    elif vram_mb < 4000 or device == "cpu":
        logger.info("Low VRAM — enabling sequential CPU offloading")
        pipeline.enable_sequential_cpu_offload()
    else:
        pipeline = pipeline.to(device)

        if vram_mb < 8000:
            logger.info("Moderate VRAM — enabling attention slicing + VAE slicing")
            pipeline.enable_attention_slicing()
            pipeline.enable_vae_slicing()
        elif vram_mb < 12000:
            logger.info("Good VRAM — enabling attention slicing")
            pipeline.enable_attention_slicing()
        else:
            logger.info("Plenty of VRAM — no memory optimizations needed")

    # Detect pipeline type for generation arg adjustments (needed for optimizer decisions)
    detected_type = pipeline_type
    if detected_type is None:
        pipeline_class = type(pipeline).__name__
        if "ZImage" in pipeline_class:
            detected_type = "zimage"
        elif "Flux" in pipeline_class:
            detected_type = "flux"
        elif "XL" in pipeline_class or "SDXL" in pipeline_class:
            detected_type = "sdxl"
        elif "SD3" in pipeline_class:
            detected_type = "sd3"
        else:
            detected_type = "sd"
    logger.info(f"Pipeline type: {detected_type} ({type(pipeline).__name__})")

    # --- Optimization order matters! Do NOT reorder. ---
    # 1. Attention backend must come before torch.compile (compile captures the graph)
    # 2. channels_last must come before torch.compile
    # 3. Scheduler swap must come before any forward pass (including warmup)
    # 4. torch.compile must come after all other pipeline modifications
    # 5. Warmup must come after torch.compile

    if device == "cuda":
        _apply_cuda_optimizations(pipeline)
    elif device == "mps":
        _apply_mps_optimizations(pipeline)

    if detected_type not in _DIT_TYPES:
        _apply_optimal_scheduler(pipeline)

    if device == "cuda":
        _try_compile(pipeline, device)
    if device in ("cuda", "mps"):
        _warmup(pipeline, device, dtype)

    # TAESD live preview disabled for now — causes 16 GB Metal allocation crash
    # on Apple Silicon with <32 GB RAM. Re-enable with memory guard later.
    # _load_taesd(detected_type, dtype, device)

    if on_progress:
        on_progress({"stage": "ready", "message": "Model loaded and ready"})

    state = DiffusersState(
        pipeline=pipeline,
        model_id=model_id,
        pipeline_type=detected_type,
        device=device,
        available_memory_mb=vram_mb,
        mps_memory_mode=initial_mps_memory_mode,
    )

    # DeepCache + ToMe — skip for DiT architectures (no UNet).
    # DeepCacheSDHelper crashes (not just skips) when pipeline has no 'unet' attribute.
    if detected_type not in _DIT_TYPES:
        _apply_deepcache(state, cache_interval=3)
        _apply_tome(state, ratio=0.4)

    return state


def generate(
    state: DiffusersState,
    prompt: str,
    negative_prompt: str = "",
    width: int = 512,
    height: int = 512,
    steps: int = 20,
    guidance_scale: float = 7.5,
    seed: int | None = None,
    step_callback: Callable | None = None,
) -> tuple[Image.Image, BackendMetrics]:
    """
    Generate an image using a loaded Diffusers pipeline.

    Returns (PIL.Image, BackendMetrics) — does NOT encode to base64 or save
    to gallery. That stays in the engine orchestrator.
    """
    import torch

    if state is None or state.pipeline is None:
        raise RuntimeError("No pipeline loaded — call load_model() first")

    # Determine seed
    if seed is not None:
        actual_seed = seed
    else:
        actual_seed = torch.randint(0, 2**32 - 1, (1,)).item()

    # MPS generators have known issues — use CPU generator for MPS
    generator_device = "cpu" if state.device == "mps" else state.device
    generator = torch.Generator(device=generator_device).manual_seed(actual_seed)

    logger.info(
        f"Generating: '{prompt[:80]}...' | {width}x{height} | "
        f"{steps} steps | seed={actual_seed}"
    )

    _configure_mps_generation_memory(state, width=width, height=height)

    start = time.perf_counter()

    # Build pipeline args based on model type
    pipe_kwargs: dict = {
        "prompt": prompt,
        "width": width,
        "height": height,
        "num_inference_steps": steps,
        "generator": generator,
    }

    if state.pipeline_type == "flux":
        # FLUX doesn't use negative_prompt or guidance_scale the same way
        # FLUX.1-schnell uses guidance_scale=0, dev uses 3.5
        pipe_kwargs["guidance_scale"] = (
            0.0 if "schnell" in (state.model_id or "").lower() else 3.5
        )
    elif state.pipeline_type == "zimage":
        # Z Image Turbo: distilled model, no CFG, no negative prompt
        pipe_kwargs["guidance_scale"] = 0.0
    else:
        # Standard SD / SDXL / SD3
        pipe_kwargs["negative_prompt"] = negative_prompt or None
        pipe_kwargs["guidance_scale"] = guidance_scale

    if step_callback is not None:
        def _cb(pipe, step_index, timestep, callback_kwargs):
            preview_image = None
            if _taesd is not None:
                try:
                    latents = callback_kwargs.get("latents")
                    if latents is not None:
                        with torch.no_grad():
                            decoded = _taesd.decode(latents).sample
                            decoded = (decoded / 2 + 0.5).clamp(0, 1)
                            # Convert tensor to PIL without torchvision
                            import numpy as np
                            from PIL import Image as PILImage
                            arr = (decoded[0].permute(1, 2, 0).cpu().numpy() * 255).astype(np.uint8)
                            preview_image = PILImage.fromarray(arr)
                            # Resize to ~256px max dimension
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

    result = state.pipeline(**pipe_kwargs)
    image = result.images[0]

    # Black image detection: MPS fp16 can intermittently produce NaN latents
    # that decode to all-black pixels.  Detect and retry once with a fresh seed.
    import numpy as np
    arr = np.array(image)
    if arr.mean() < 1.0 and state.device == "mps":
        logger.warning("Black image detected (MPS fp16 NaN) — retrying with different seed")
        retry_seed = (actual_seed + 1) % (2**32)
        generator = torch.Generator(device=generator_device).manual_seed(retry_seed)
        pipe_kwargs["generator"] = generator
        # Remove callback to avoid double-counting steps
        pipe_kwargs.pop("callback_on_step_end", None)
        pipe_kwargs.pop("callback_on_step_end_tensor_inputs", None)
        result = state.pipeline(**pipe_kwargs)
        image = result.images[0]
        actual_seed = retry_seed
        arr = np.array(image)
        if arr.mean() < 1.0:
            logger.error("Black image on retry — possible MPS driver issue")

    elapsed = time.perf_counter() - start

    # Compute metrics
    its = steps / elapsed if elapsed > 0 else 0.0

    peak_memory_mb = 0
    if state.device == "cuda":
        peak_memory_mb = torch.cuda.max_memory_allocated() // (1024 * 1024)
    # MPS doesn't expose peak memory — leave as 0

    # Aggressive memory cleanup after generation
    del result, generator, pipe_kwargs
    release_device_memory(state.device)

    backend_name = f"diffusers-{state.device}"

    elapsed_rounded = round(elapsed, 2)
    logger.info(f"Generation complete in {elapsed_rounded}s ({its:.2f} it/s)")

    metrics = BackendMetrics(
        time_seconds=elapsed_rounded,
        iterations_per_second=round(its, 2),
        peak_memory_mb=peak_memory_mb,
        backend_name=backend_name,
    )

    return image, metrics


def unload(state: DiffusersState | None) -> None:
    """
    Free GPU memory by clearing the pipeline and device caches.

    Handles both CUDA and MPS cache clearing (engine.py was missing MPS).
    Safe to call with None.
    """
    global _taesd, _taesd_pipeline_type

    if state is None:
        return

    # Unload order: DeepCache first (holds pipeline ref), then ToMe, then pipeline
    _disable_deepcache(state)
    _remove_tome(state)

    state.pipeline = None
    _taesd = None
    _taesd_pipeline_type = None

    # Break reference cycles before clearing device caches
    release_device_memory(state.device)

    logger.info("Diffusers pipeline unloaded, memory freed")
