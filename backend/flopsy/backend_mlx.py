"""
MLX-native inference backend for FLUX/DiT models on Apple Silicon.
Uses mflux library. Only imported on macOS when mflux is installed.
"""

from __future__ import annotations
import gc
import logging
import platform
import time
from dataclasses import dataclass

import psutil

logger = logging.getLogger(__name__)


def is_available() -> bool:
    """Check if mflux is installed and we're on macOS."""
    try:
        import mflux  # noqa: F401
        return platform.system() == "Darwin"
    except ImportError:
        return False


# HuggingFace model ID → (mflux config name, model class path, approx size MB)
MFLUX_MODEL_MAP = {
    "black-forest-labs/FLUX.1-schnell": "schnell",
    "black-forest-labs/FLUX.1-dev": "dev",
    "black-forest-labs/FLUX.2-klein-4B": "flux2_klein_4b",
    "black-forest-labs/FLUX.2-klein-9B": "flux2_klein_9b",
    "Tongyi-MAI/Z-Image-Turbo": "z_image_turbo",
    "filipstrand/Z-Image-Turbo-mflux-4bit": "z_image_turbo",
}

# Pre-quantized model paths — load with quantize=None, weights already quantized.
# Maps model_id → (mflux HF repo path, effective quantize level for display).
PREQUANTIZED_MODELS = {
    "filipstrand/Z-Image-Turbo-mflux-4bit": ("filipstrand/Z-Image-Turbo-mflux-4bit", 4),
}

# Models where guidance should be 0 or omitted (distilled, no CFG)
NO_CFG_MODELS = {"schnell", "z_image_turbo"}

# Approximate fp16 model sizes in MB for quantization decisions
MODEL_SIZES_MB = {
    "schnell": 22500,
    "dev": 22500,
    "flux2_klein_4b": 12000,
    "flux2_klein_9b": 18000,
    "z_image_turbo": 12000,
}

# Config name → (class import path, class name)
_MODEL_CLASSES = {
    "schnell": ("mflux.models.flux.variants.txt2img.flux", "Flux1"),
    "dev": ("mflux.models.flux.variants.txt2img.flux", "Flux1"),
    "flux2_klein_4b": ("mflux.models.flux2.variants.txt2img.flux2_klein", "Flux2Klein"),
    "flux2_klein_9b": ("mflux.models.flux2.variants.txt2img.flux2_klein", "Flux2Klein"),
    "z_image_turbo": ("mflux.models.z_image.variants.z_image", "ZImage"),
}


@dataclass
class MLXState:
    model: object          # Flux1 instance
    model_id: str
    mflux_name: str
    quantize: int | None   # None, 4, or 8


def choose_quantization(model_size_mb: int) -> int | None:
    """Pick quantization level based on currently available memory.

    Uses live psutil reading (available, not total) so it accounts for
    Chrome, Slack, etc. eating memory at decision time.

    Inference needs ~2x model weight size (weights + activations + KV cache).
    Being too aggressive with precision causes memory pressure → swap → slow.
    """
    available_mb = psutil.virtual_memory().available // (1024 * 1024)
    usable = available_mb - 4000  # Reserve 4 GB for OS + other apps during inference

    # Estimate runtime memory need as ~2x weight size
    runtime_fp16 = model_size_mb * 2
    runtime_q8 = model_size_mb * 1.0  # q8 weights ~50% smaller, plus activations

    if usable >= runtime_fp16:
        return None
    elif usable >= runtime_q8:
        return 8
    else:
        return 4


def load_model(model_id: str, quantize: int | None = None) -> MLXState:
    """Load a FLUX model via mflux.

    mflux manages its own weight downloads via HuggingFace Hub cache.
    Do NOT pass local Diffusers-format weights — mflux needs its own format.
    """
    mflux_name = MFLUX_MODEL_MAP.get(model_id)
    if not mflux_name:
        raise ValueError(f"Model {model_id} not supported by MLX backend. "
                         f"Supported: {list(MFLUX_MODEL_MAP.keys())}")

    # Pre-quantized models: skip quantization, pass model_path instead
    prequant = PREQUANTIZED_MODELS.get(model_id)
    if prequant:
        model_path, display_quant = prequant
        quantize = None  # Weights already quantized
        logger.info(f"Loading {model_id} via mflux as '{mflux_name}' (pre-quantized q{display_quant})")
    else:
        model_path = None
        display_quant = quantize
        q_label = f" (q{quantize})" if quantize else ""
        logger.info(f"Loading {model_id} via mflux as '{mflux_name}'{q_label}")

    import importlib
    from mflux.models.flux.variants.txt2img.flux import ModelConfig

    # Resolve model class dynamically
    class_info = _MODEL_CLASSES.get(mflux_name)
    if not class_info:
        raise ValueError(f"No model class mapping for '{mflux_name}'")
    module = importlib.import_module(class_info[0])
    model_cls = getattr(module, class_info[1])

    # Get the config for this model
    config_fn = getattr(ModelConfig, mflux_name, None)
    if config_fn is None:
        raise ValueError(f"ModelConfig has no config for '{mflux_name}'")

    load_kwargs = {
        "model_config": config_fn(),
        "quantize": quantize,
    }
    if model_path:
        load_kwargs["model_path"] = model_path

    model = model_cls(**load_kwargs)

    return MLXState(model=model, model_id=model_id,
                    mflux_name=mflux_name, quantize=display_quant)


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
    """Generate image. Returns (PIL.Image, BackendMetrics)."""
    from flopsy.engine import BackendMetrics

    generate_kwargs = {
        "seed": seed,
        "prompt": prompt,
        "num_inference_steps": steps,
        "height": height,
        "width": width,
    }

    # Wire guidance for non-distilled models (dev benefits from ~3.5)
    if state.mflux_name not in NO_CFG_MODELS:
        generate_kwargs["guidance"] = guidance_scale

    # Register step progress callback via mflux's CallbackRegistry.
    # The model holds a CallbackRegistry at .callbacks — we register an
    # object with call_in_loop() to get called each denoising step.
    if step_callback:
        class _StepReporter:
            def call_in_loop(self, t, seed, prompt, latents, config, time_steps):
                step_callback(t + 1, steps, None)
        state.model.callbacks.register(_StepReporter())

    # Clear MLX cache before generation to prevent memory pressure buildup
    try:
        import mlx.core as mx
        mx.metal.clear_cache()
    except (AttributeError, ImportError):
        pass

    # Snapshot and restore in_loop callbacks so our reporter doesn't accumulate
    original_in_loop = list(state.model.callbacks.in_loop)
    start = time.perf_counter()
    try:
        result = state.model.generate_image(**generate_kwargs)
    finally:
        state.model.callbacks.in_loop = original_in_loop
    elapsed = time.perf_counter() - start

    # mflux returns GeneratedImage — extract PIL image
    image = result.image if hasattr(result, 'image') else result

    # Peak memory + clear cache after generation
    peak_mem = 0
    try:
        import mlx.core as mx
        peak_mem = mx.metal.get_peak_memory() // (1024 * 1024)
        mx.metal.clear_cache()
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
    """Free MLX memory aggressively.

    MLX uses Metal memory pools that aren't returned to the OS immediately.
    When switching to Diffusers/MPS, PyTorch needs that Metal memory.
    We must force MLX to release everything.
    """
    if state is not None:
        # Clear all references to model internals
        state.model = None
        del state
    # Multiple GC passes to catch reference cycles
    gc.collect()
    gc.collect()
    try:
        import mlx.core as mx
        # clear_cache releases the MLX memory pool back to the system
        if hasattr(mx, 'clear_cache'):
            mx.clear_cache()
        elif hasattr(mx.metal, 'clear_cache'):
            mx.metal.clear_cache()
        # Set cache limit to 0 temporarily to force release, then reset
        if hasattr(mx.metal, 'set_cache_limit'):
            mx.metal.set_cache_limit(0)
            mx.metal.set_cache_limit(0)  # Keep at 0 — let MLX re-expand on next use
    except (AttributeError, ImportError):
        pass
    gc.collect()
    logger.info("MLX model unloaded")
