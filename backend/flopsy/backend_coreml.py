"""
Core ML inference backend for SD 1.5 / SDXL on macOS.

Uses Apple's ml-stable-diffusion pipeline for GPU + ANE acceleration.
Models must be pre-converted to .mlpackage format (see coreml_convert.py)
or downloaded pre-converted from Apple's HuggingFace repos.

Only available on macOS with coremltools installed. Falls back to Diffusers if unavailable.

NOTE: ml-stable-diffusion is unmaintained and requires a monkey-patch for
CLIPFeatureExtractor → CLIPImageProcessor. This is applied at import time below.
"""

from __future__ import annotations

import gc
import logging
import platform
import time
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

COREML_CACHE_DIR = Path.home() / ".flopsy" / "models" / "coreml"

# Pre-converted Core ML models on HuggingFace (Apple's repos)
PRECONVERTED_COREML = {
    "runwayml/stable-diffusion-v1-5": "apple/coreml-stable-diffusion-v1-5",
    "stabilityai/stable-diffusion-xl-base-1.0": "apple/coreml-stable-diffusion-xl-base",
}


def is_available() -> bool:
    """Check if Core ML inference is available on this system."""
    if platform.system() != "Darwin":
        return False
    try:
        import coremltools  # noqa: F401
        return True
    except ImportError:
        return False


def has_cached_model(model_id: str) -> bool:
    """Check if a Core ML conversion exists in cache."""
    safe_name = model_id.replace("/", "--").replace(":", "--")
    model_dir = COREML_CACHE_DIR / safe_name
    if not model_dir.exists():
        return False
    # Look for any directory containing .mlpackage files that include
    # unet, text_encoder, and vae_decoder (Apple uses verbose naming)
    return _find_mlpackage_dir(model_dir) is not None


def _find_mlpackage_dir(model_dir: Path) -> Path | None:
    """Search model_dir tree for a directory with unet + text_encoder + vae_decoder .mlpackage files."""
    # Check common locations: root, original/packages/
    for base in [model_dir, model_dir / "original" / "packages"]:
        if not base.exists():
            continue
        packages = [p.name.lower() for p in base.iterdir() if p.suffix == ".mlpackage"]
        has_unet = any("unet" in p and "chunk" not in p for p in packages)
        has_text = any("text_encoder" in p for p in packages)
        has_vae = any("vae_decoder" in p for p in packages)
        if has_unet and has_text and has_vae:
            return base
    return None


def _resolve_mlpackage_dir(model_id: str) -> Path:
    """Find the directory containing .mlpackage files for a cached model."""
    safe_name = model_id.replace("/", "--").replace(":", "--")
    model_dir = COREML_CACHE_DIR / safe_name
    result = _find_mlpackage_dir(model_dir)
    if result is None:
        raise ValueError(f"No .mlpackage files found for {model_id}")
    return result


def download_preconverted(model_id: str) -> Path | None:
    """Download pre-converted Core ML model from Apple's Hub repos."""
    hub_id = PRECONVERTED_COREML.get(model_id)
    if not hub_id:
        return None

    from huggingface_hub import snapshot_download
    safe_name = model_id.replace("/", "--").replace(":", "--")
    output_dir = COREML_CACHE_DIR / safe_name

    logger.info(f"Downloading pre-converted Core ML model: {hub_id}")
    snapshot_download(
        hub_id,
        allow_patterns=["original/packages/*"],  # ORIGINAL attention for Mac
        local_dir=str(output_dir),
        local_dir_use_symlinks=False,
    )
    return output_dir


def _import_get_coreml_pipe():
    """Import get_coreml_pipe with the CLIPFeatureExtractor monkey-patch."""
    import transformers
    if not hasattr(transformers, 'CLIPFeatureExtractor'):
        transformers.CLIPFeatureExtractor = transformers.CLIPImageProcessor

    from python_coreml_stable_diffusion.pipeline import get_coreml_pipe
    return get_coreml_pipe


@dataclass
class CoreMLState:
    pipeline: object     # python_coreml_stable_diffusion pipeline
    model_id: str
    pipeline_type: str   # "sd" or "sdxl"
    model_dir: Path


def load_model(model_id: str, compute_unit: str = "CPU_AND_GPU", on_progress=None) -> CoreMLState:
    """Load a pre-converted Core ML model.

    Args:
        model_id: HuggingFace model ID (must have cached .mlpackage files)
        compute_unit: "ALL" (GPU+ANE), "CPU_AND_GPU", "CPU_AND_NE"
                      For Mac desktop, "CPU_AND_GPU" is usually fastest.
        on_progress: Optional callback for load progress reporting.
    """
    from diffusers import StableDiffusionPipeline, StableDiffusionXLPipeline

    if on_progress:
        on_progress({"stage": "loading", "message": "Initializing Core ML runtime..."})

    if not has_cached_model(model_id):
        raise ValueError(
            f"No Core ML conversion found for {model_id}. "
            f"Use the 'Optimize for Apple Silicon' button or run: "
            f"python -m flopsy.coreml_convert {model_id}")

    model_dir = _resolve_mlpackage_dir(model_id)

    # get_coreml_pipe expects compute_unit as a string name, not enum
    valid_units = {"ALL", "CPU_AND_GPU", "CPU_AND_NE"}
    if compute_unit not in valid_units:
        compute_unit = "CPU_AND_GPU"

    # Detect pipeline type
    pipeline_type = "sd"
    if "xl" in model_id.lower() or "sdxl" in model_id.lower():
        pipeline_type = "sdxl"

    logger.info(f"Loading Core ML model: {model_dir} (compute_unit={compute_unit}, type={pipeline_type})")

    if on_progress:
        on_progress({"stage": "loading", "message": "Loading PyTorch pipeline for tokenizer/scheduler..."})

    # Load the PyTorch pipeline to get tokenizer, scheduler, etc.
    # get_coreml_pipe replaces the heavy components (unet, vae, text_encoder) with Core ML
    pipe_cls = StableDiffusionXLPipeline if pipeline_type == "sdxl" else StableDiffusionPipeline
    try:
        pytorch_pipe = pipe_cls.from_pretrained(
            model_id,
            torch_dtype="auto",
            safety_checker=None,
            requires_safety_checker=False,
        )
    except Exception:
        # If HF download fails, try loading from local flopsy models dir
        local_path = Path.home() / ".flopsy" / "models" / model_id.replace("/", "--")
        pytorch_pipe = pipe_cls.from_pretrained(
            str(local_path),
            torch_dtype="auto",
            safety_checker=None,
            requires_safety_checker=False,
        )

    if on_progress:
        on_progress({"stage": "loading", "message": "Compiling Core ML model (first load may take a few minutes)..."})

    get_coreml_pipe = _import_get_coreml_pipe()
    pipe = get_coreml_pipe(
        pytorch_pipe=pytorch_pipe,
        mlpackages_dir=str(model_dir),
        model_version=model_id,
        compute_unit=compute_unit,
        delete_original_pipe=True,
    )

    if on_progress:
        on_progress({"stage": "ready", "message": "Core ML model loaded and ready"})

    return CoreMLState(
        pipeline=pipe,
        model_id=model_id,
        pipeline_type=pipeline_type,
        model_dir=model_dir,
    )


def generate(
    state: CoreMLState,
    prompt: str,
    negative_prompt: str,
    width: int,
    height: int,
    steps: int,
    guidance_scale: float,
    seed: int,
) -> tuple:
    """Generate image via Core ML pipeline. Returns (PIL.Image, BackendMetrics).

    NOTE: No step_callback support. Apple's pipeline does not expose per-step
    callbacks. The engine should show an indeterminate progress indicator.
    """
    from flopsy.engine import BackendMetrics

    start = time.perf_counter()

    result = state.pipeline(
        prompt=prompt,
        negative_prompt=negative_prompt if negative_prompt else None,
        height=height,
        width=width,
        num_inference_steps=steps,
        guidance_scale=guidance_scale,
    )

    elapsed = time.perf_counter() - start
    image = result.images[0]

    metrics = BackendMetrics(
        time_seconds=round(elapsed, 2),
        iterations_per_second=round(steps / elapsed, 2) if elapsed > 0 else 0,
        peak_memory_mb=0,  # Core ML doesn't expose peak memory easily
        backend_name="coreml",
    )
    return image, metrics


def unload(state: CoreMLState | None) -> None:
    if state is not None:
        state.pipeline = None
        del state
    gc.collect()
    logger.info("Core ML model unloaded")
