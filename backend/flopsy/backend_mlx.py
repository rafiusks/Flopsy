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


# HuggingFace model ID → mflux model name
MFLUX_MODEL_MAP = {
    "black-forest-labs/FLUX.1-schnell": "schnell",
    "black-forest-labs/FLUX.1-dev": "dev",
}

# Models where guidance_scale should be 0 (distilled, no CFG)
NO_CFG_MODELS = {"schnell"}

# Approximate fp16 model sizes in MB for quantization decisions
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

    Uses live psutil reading (available, not total) so it accounts for
    Chrome, Slack, etc. eating memory at decision time.
    """
    available_mb = psutil.virtual_memory().available // (1024 * 1024)
    usable = available_mb - 2000  # Reserve 2 GB headroom for OS

    if usable >= model_size_mb * 1.3:
        return None   # Full precision with headroom
    elif usable >= model_size_mb * 0.6:
        return 8      # 8-bit (~50% memory reduction)
    else:
        return 4      # 4-bit (~75% memory reduction)


def load_model(model_id: str, quantize: int | None = None) -> MLXState:
    """Load a FLUX model via mflux."""
    mflux_name = MFLUX_MODEL_MAP.get(model_id)
    if not mflux_name:
        raise ValueError(f"Model {model_id} not supported by MLX backend. "
                         f"Supported: {list(MFLUX_MODEL_MAP.keys())}")

    q_label = f" (q{quantize})" if quantize else ""
    logger.info(f"Loading {model_id} via mflux as '{mflux_name}'{q_label}")

    # IMPORTANT: The mflux API may use either:
    #   Flux1.from_name(mflux_name, quantize=quantize)
    # or:
    #   Flux1(model_config=ModelConfig.schnell(), quantize=quantize)
    # Check the installed version. Try from_name first, fall back to constructor.
    from mflux import Flux1
    try:
        model = Flux1.from_name(mflux_name, quantize=quantize)
    except AttributeError:
        # Older API — use constructor with ModelConfig
        from mflux import ModelConfig
        config_map = {
            "schnell": ModelConfig.schnell,
            "dev": ModelConfig.dev,
        }
        model = Flux1(model_config=config_map[mflux_name](), quantize=quantize)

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
    """Generate image. Returns (PIL.Image, BackendMetrics)."""
    from mflux import Config
    from flopsy.engine import BackendMetrics

    config = Config(num_inference_steps=steps, height=height, width=width)

    generate_kwargs = {"prompt": prompt, "seed": seed, "config": config}

    # Wire guidance_scale for non-distilled models
    if state.mflux_name not in NO_CFG_MODELS:
        generate_kwargs["guidance_scale"] = guidance_scale

    start = time.perf_counter()
    image = state.model.generate_image(**generate_kwargs)
    elapsed = time.perf_counter() - start

    # Peak memory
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
    """Free MLX memory."""
    if state is not None:
        del state.model
    gc.collect()
    try:
        import mlx.core as mx
        mx.metal.clear_cache()
    except (AttributeError, ImportError):
        pass
    logger.info("MLX model unloaded")
