"""Model architecture and generation policy helpers."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from flopsy.utils import safe_model_name

logger = logging.getLogger(__name__)


# native = what the model was trained on (best quality).
# max    = hard ceiling — requesting above this is clamped to prevent OOM.
RESOLUTION_LIMITS = {
    "sd":     {"native": 512,  "max": 768},
    "sdxl":   {"native": 1024, "max": 1536},
    "sd3":    {"native": 1024, "max": 1536},
    "flux":   {"native": 1024, "max": 1536},
    "zimage": {"native": 1024, "max": 1536},
}


# UI arch taxonomy → pipeline-type token. The UI groups SDXL fine-tunes
# (pony/illustrious/noob) and SD flavors (sd15/sd21) separately for display,
# but backend dispatch and resolution clamping only care about the family.
UI_ARCH_TO_PIPELINE: dict[str, str] = {
    "sd15": "sd",
    "sd21": "sd",
    "pony": "sdxl",
    "illustrious": "sdxl",
    "noob": "sdxl",
    "z-image": "zimage",
}


PERF_PRESETS = {
    "quality":  {"deepcache_interval": None, "tome_ratio": None},
    "balanced": {"deepcache_interval": 3,    "tome_ratio": 0.4},
    "speed":    {"deepcache_interval": 5,    "tome_ratio": 0.6},
    "maximum":  {"deepcache_interval": 5,    "tome_ratio": 0.75},
}


def ui_arch_to_pipeline_type(ui_arch: str) -> str:
    return UI_ARCH_TO_PIPELINE.get(ui_arch, ui_arch)


def detect_pipeline_type(model_id: str, model_path: str | Path) -> str:
    """Detect model architecture: sd, sdxl, sd3, flux, or zimage."""
    index_path = Path(model_path) / "model_index.json"
    if index_path.exists():
        try:
            config = json.loads(index_path.read_text())
            cls = config.get("_class_name", "")
            if "ZImage" in cls:
                return "zimage"
            if "Flux" in cls:
                return "flux"
            if "XL" in cls or "SDXL" in cls:
                return "sdxl"
            if "SD3" in cls:
                return "sd3"
            return "sd"
        except (json.JSONDecodeError, OSError):
            pass

    try:
        from flopsy.sources import FEATURED_MODELS
        mid_safe = safe_model_name(model_id)
        for fm in FEATURED_MODELS:
            if (fm.id == model_id or safe_model_name(fm.id) == mid_safe) \
                    and hasattr(fm, "arch") and fm.arch:
                return ui_arch_to_pipeline_type(fm.arch)
    except ImportError:
        pass

    mid = model_id.lower()
    if "zimage" in mid or "z-image" in mid:
        return "zimage"
    if "flux" in mid:
        return "flux"
    if "sdxl" in mid or mid.endswith("-xl") or "/xl-" in mid or "-xl-" in mid:
        return "sdxl"
    if "sd3" in mid or "stable-diffusion-3" in mid:
        return "sd3"
    return "sd"


def get_resolution_limits_for_pipeline(pipeline_type: str) -> dict[str, int]:
    """Return native and max resolution limits for a pipeline type."""
    return RESOLUTION_LIMITS.get(pipeline_type, RESOLUTION_LIMITS["sd"])


def max_fast_steps_for_pipeline(pipeline_type: str | None) -> int:
    """Return the maximum safe step count for fast-generation modes."""
    return 9 if pipeline_type == "zimage" else 8


def resolve_perf_preset(request) -> None:
    """Expand perf_preset into concrete DeepCache/ToMe params on the request."""
    if not request.perf_preset:
        return
    preset = PERF_PRESETS.get(request.perf_preset)
    if not preset:
        logger.warning("Unknown perf_preset '%s', ignoring", request.perf_preset)
        return
    request.deepcache_interval = preset["deepcache_interval"]
    request.tome_ratio = preset["tome_ratio"]


def apply_fast_generation_policy(
    request,
    *,
    is_fast_gen: bool,
    lcm_active: bool,
    pipeline_type: str | None,
) -> None:
    """Apply fast-generation prompt and step constraints in-place."""
    if not is_fast_gen and not lcm_active:
        return

    request.guidance_scale = 0.0
    request.negative_prompt = ""
    max_steps = max_fast_steps_for_pipeline(pipeline_type)
    if request.steps > max_steps:
        logger.info(
            "Fast-gen model: clamping steps from %s to %s",
            request.steps,
            max_steps,
        )
        request.steps = max_steps


def clamp_resolution(request, limits: dict[str, int]) -> bool:
    """Clamp request width/height to policy limits. Returns True if changed."""
    max_px = limits["max"]
    clamped = False
    if request.width > max_px:
        logger.warning(
            "Width %s exceeds max %s for model, clamping",
            request.width,
            max_px,
        )
        request.width = max_px
        clamped = True
    if request.height > max_px:
        logger.warning(
            "Height %s exceeds max %s for model, clamping",
            request.height,
            max_px,
        )
        request.height = max_px
        clamped = True
    if clamped:
        logger.info("Clamped resolution to %sx%s", request.width, request.height)
    return clamped
