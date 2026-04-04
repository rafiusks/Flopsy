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

import torch

if TYPE_CHECKING:
    from PIL import Image

from flopsy.engine import BackendMetrics

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

@dataclass
class DiffusersState:
    """Mutable state for a loaded Diffusers pipeline."""
    pipeline: object  # StableDiffusionPipeline | FluxPipeline | etc.
    model_id: str
    pipeline_type: str  # "sd" | "sdxl" | "sd3" | "flux"
    device: str         # "cuda" | "mps" | "cpu"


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

    # Apply memory optimizations based on available VRAM
    if vram_mb < 4000 or device == "cpu":
        logger.info("Low VRAM detected — enabling sequential CPU offloading")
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

    # Detect pipeline type for generation arg adjustments
    detected_type = pipeline_type
    if detected_type is None:
        pipeline_class = type(pipeline).__name__
        if "Flux" in pipeline_class:
            detected_type = "flux"
        elif "XL" in pipeline_class or "SDXL" in pipeline_class:
            detected_type = "sdxl"
        elif "SD3" in pipeline_class:
            detected_type = "sd3"
        else:
            detected_type = "sd"
    logger.info(f"Pipeline type: {detected_type} ({type(pipeline).__name__})")

    if on_progress:
        on_progress({"stage": "ready", "message": "Model loaded and ready"})

    return DiffusersState(
        pipeline=pipeline,
        model_id=model_id,
        pipeline_type=detected_type,
        device=device,
    )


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
    else:
        # Standard SD / SDXL / SD3
        pipe_kwargs["negative_prompt"] = negative_prompt or None
        pipe_kwargs["guidance_scale"] = guidance_scale

    if step_callback is not None:
        pipe_kwargs["callback_on_step_end"] = step_callback

    result = state.pipeline(**pipe_kwargs)

    elapsed = time.perf_counter() - start
    image = result.images[0]

    # Compute metrics
    its = steps / elapsed if elapsed > 0 else 0.0

    peak_memory_mb = 0
    if state.device == "cuda":
        peak_memory_mb = torch.cuda.max_memory_allocated() // (1024 * 1024)
    # MPS doesn't expose peak memory — leave as 0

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
    if state is None:
        return

    state.pipeline = None

    if state.device == "cuda":
        torch.cuda.empty_cache()
    elif state.device == "mps":
        torch.mps.empty_cache()

    logger.info("Diffusers pipeline unloaded, memory freed")
