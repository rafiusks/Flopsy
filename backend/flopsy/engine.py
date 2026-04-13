"""
Inference engine — dispatch orchestrator.

Thin layer that picks the right backend (MLX or Diffusers), calls it,
saves results to gallery, and returns metrics. Does NOT contain pipeline
logic — that lives in backend_diffusers.py / backend_mlx.py.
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

from flopsy.hardware import SystemProfile, Accelerator, detect_hardware
from flopsy.utils import expand_prompt_variables, expand_prompt_wildcards, safe_model_name

logger = logging.getLogger(__name__)

# Resolution limits per pipeline type.
# native = what the model was trained on (best quality).
# max    = hard ceiling — requesting above this is clamped to prevent OOM.
RESOLUTION_LIMITS = {
    "sd":     {"native": 512,  "max": 768},
    "sdxl":   {"native": 1024, "max": 1536},
    "sd3":    {"native": 1024, "max": 1536},
    "flux":   {"native": 1024, "max": 1536},
    "zimage": {"native": 1024, "max": 1536},
}

# MLX backend availability (only on Apple Silicon with mflux installed)
try:
    from flopsy import backend_mlx
    backend_mlx_available = backend_mlx.is_available()
except ImportError:
    backend_mlx_available = False


# UI arch taxonomy → pipeline-type token. The UI groups SDXL fine-tunes
# (pony/illustrious/noob) and SD flavors (sd15/sd21) separately for display,
# but downstream dispatch and resolution clamping only care about the family.
_UI_ARCH_TO_PIPELINE: dict[str, str] = {
    "sd15": "sd",
    "sd21": "sd",
    "pony": "sdxl",
    "illustrious": "sdxl",
    "noob": "sdxl",
    "z-image": "zimage",
}


def _ui_arch_to_pipeline_type(ui_arch: str) -> str:
    return _UI_ARCH_TO_PIPELINE.get(ui_arch, ui_arch)


PERF_PRESETS = {
    "quality":  {"deepcache_interval": None, "tome_ratio": None},
    "balanced": {"deepcache_interval": 3,    "tome_ratio": 0.4},
    "speed":    {"deepcache_interval": 5,    "tome_ratio": 0.6},
    "maximum":  {"deepcache_interval": 5,    "tome_ratio": 0.75},
}


class GenerationCancelled(Exception):
    """Raised inside step_callback when a generation is cancelled."""
    pass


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
    pins: dict[str, str] | None = None
    # Performance tuning (optional -- defaults applied at load time)
    deepcache_interval: int | None = None   # None = use load-time default (3)
    tome_ratio: float | None = None         # None = use load-time default (0.4)
    perf_preset: str | None = None          # "quality", "balanced", "speed", "maximum"
    # Auto-upscale after generation (optional)
    auto_upscale: int | None = None         # None = off, 2 or 4 = scale factor
    upscaler_model: str = "realesrgan-x4plus"
    # Skip gallery save (for benchmarks/tests)
    save_to_gallery: bool = True


@dataclass
class GenerationResult:
    image_base64: str       # PNG encoded as base64
    seed_used: int
    time_seconds: float
    model_id: str
    gallery_id: str = ""
    iterations_per_second: float = 0.0
    peak_memory_mb: int = 0
    backend_name: str = ""


@dataclass
class BackendMetrics:
    """Metrics returned by a backend after generation."""
    time_seconds: float
    iterations_per_second: float
    peak_memory_mb: int
    backend_name: str  # "mflux", "mflux-q4", "diffusers-cuda", "diffusers-mps"


class InferenceEngine:
    """
    Dispatch orchestrator — picks the right backend, loads models,
    generates images, and saves results to gallery.

    Backend state is held externally (DiffusersState / MLXState).
    Only one backend is active at a time.
    """

    def __init__(
        self,
        profile: SystemProfile | None = None,
        models_dir: str | None = None,
        gallery_dir: str | None = None,
    ):
        self.profile = profile or detect_hardware()
        self.models_dir = Path(models_dir) if models_dir else Path.home() / ".flopsy" / "models"
        self.gallery_dir = Path(gallery_dir) if gallery_dir else Path.home() / ".flopsy" / "gallery"
        self.gallery_dir.mkdir(parents=True, exist_ok=True)

        # Backend state — only one loaded at a time
        self._mlx_state = None
        self._coreml_state = None
        self._diff_state = None
        self._active_backend: str | None = None  # "mlx", "coreml", or "diffusers"
        self._current_model_id: str | None = None
        self._lcm_active: bool = False
        self._upscaler_state = None   # UpscalerState | None
        self._face_restore_state = None  # FaceRestoreState | None

        self._device = self._resolve_device()
        self._dtype = self._resolve_dtype()
        self._library = None  # set by server lifespan via set_library()

    def set_library(self, library) -> None:
        """Called by the FastAPI lifespan after LibraryManager is ready."""
        self._library = library

    @property
    def current_model_id(self) -> str | None:
        return self._current_model_id

    @property
    def active_backend(self) -> str | None:
        return self._active_backend

    @property
    def lcm_active(self) -> bool:
        return self._lcm_active

    def _resolve_device(self) -> str:
        """Map accelerator enum to torch device string."""
        match self.profile.recommended_accelerator:
            case Accelerator.CUDA:
                return "cuda"
            case Accelerator.MPS:
                return "mps"
            case Accelerator.ROCM:
                return "cuda"  # ROCm uses CUDA-compatible API
            case _:
                return "cpu"

    def _resolve_dtype(self):
        """Map accelerator to torch dtype."""
        import torch
        if self.profile.recommended_accelerator in (Accelerator.CUDA, Accelerator.ROCM):
            return torch.float16
        elif self.profile.recommended_accelerator == Accelerator.MPS:
            return torch.float16
        else:
            return torch.float32

    def _resolve_model_path(self, model_id: str) -> str:
        """Check if model exists in ~/.flopsy/models/, return local path or original ID."""
        local_path = self.models_dir / safe_model_name(model_id)
        if local_path.exists() and any(local_path.iterdir()):
            logger.info(f"Using local model: {local_path}")
            return str(local_path)
        return model_id

    def get_resolution_limits(self, model_id: str) -> dict:
        """Return {native, max} resolution limits for a model."""
        ptype = self._detect_pipeline_type(model_id)
        return RESOLUTION_LIMITS.get(ptype, RESOLUTION_LIMITS["sd"])

    def _use_mlx(self, model_id: str) -> bool:
        """Check if MLX backend should handle this model."""
        if self._device != "mps":
            return False
        if not backend_mlx_available:
            return False
        try:
            from flopsy.backend_mlx import MFLUX_MODEL_MAP
            return model_id in MFLUX_MODEL_MAP
        except ImportError:
            return False

    def _use_coreml(self, model_id: str) -> bool:
        """Check if a cached Core ML conversion exists for this model."""
        if self._device != "mps":
            return False
        try:
            from flopsy.backend_coreml import is_available, has_cached_model
            return is_available() and has_cached_model(model_id)
        except ImportError:
            return False

    def _detect_pipeline_type(self, model_id: str) -> str:
        """Detect model architecture: "sd", "sdxl", "sd3", "flux", "zimage"."""
        # 1. Check local model_index.json first (most reliable)
        local_path = self._resolve_model_path(model_id)
        index_path = Path(local_path) / "model_index.json"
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
                pass  # fall through to heuristic

        # 2. Check featured models registry (arch field is authoritative).
        # The registry uses the UI taxonomy (sd15/sd21/z-image/pony/...), so we
        # collapse family fine-tunes back down to pipeline tokens here.
        # model_id may arrive in either HF form (`org/repo`) or safe-name form
        # (`org--repo`), so we compare against both.
        try:
            from flopsy.sources import FEATURED_MODELS
            mid_safe = model_id.replace("/", "--")
            for fm in FEATURED_MODELS:
                if (fm.id == model_id or fm.id.replace("/", "--") == mid_safe) \
                        and hasattr(fm, "arch") and fm.arch:
                    return _ui_arch_to_pipeline_type(fm.arch)
        except ImportError:
            pass

        # 3. Heuristic from model ID (careful with false positives)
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

    def _get_featured_model_meta(self, model_id: str):
        """Look up featured model metadata, or None.

        Accepts HF form (`org/repo`) or safe-name form (`org--repo`).
        """
        try:
            from flopsy.sources import FEATURED_MODELS
            mid_safe = model_id.replace("/", "--")
            for fm in FEATURED_MODELS:
                if fm.id == model_id or fm.id.replace("/", "--") == mid_safe:
                    return fm
        except ImportError:
            pass
        return None

    def enable_lcm(self) -> dict:
        """Apply LCM-LoRA to the currently loaded model."""
        if self._active_backend != "diffusers" or self._diff_state is None:
            raise ValueError("LCM requires a loaded Diffusers model")
        if self._lcm_active:
            return {"status": "already_active"}

        # Prevent stacking: Turbo/Lightning already have their own distillation
        model_meta = self._get_featured_model_meta(self._current_model_id)
        if model_meta and getattr(model_meta, 'fast_gen', False):
            raise ValueError(
                "LCM cannot be applied to fast-gen models (Turbo/Lightning) — "
                "they already use distillation for fast generation"
            )

        from flopsy import backend_diffusers
        backend_diffusers.apply_lcm_mode(self._diff_state)
        self._lcm_active = True
        return {"status": "enabled", "model_id": self._current_model_id}

    def disable_lcm(self) -> dict:
        """Remove LCM-LoRA and restore original scheduler."""
        if not self._lcm_active:
            return {"status": "already_inactive"}

        from flopsy import backend_diffusers
        backend_diffusers.remove_lcm_mode(self._diff_state)
        self._lcm_active = False
        return {"status": "disabled", "model_id": self._current_model_id}

    def load_model(self, model_id: str, on_progress=None) -> dict:
        """Load model via appropriate backend."""
        if self._current_model_id == model_id:
            return {"backend": self._active_backend, "status": "already_loaded"}

        self.unload()
        model_path = self._resolve_model_path(model_id)

        # Try MLX first (FLUX only)
        if self._use_mlx(model_id):
            try:
                from flopsy import backend_mlx
                mflux_name = backend_mlx.MFLUX_MODEL_MAP.get(model_id, "")
                model_size = backend_mlx.MODEL_SIZES_MB.get(mflux_name, 22500)
                quantize = backend_mlx.choose_quantization(model_size_mb=model_size)

                if on_progress:
                    q_label = f" (q{quantize})" if quantize else ""
                    on_progress({"stage": "loading", "message": f"Loading via MLX{q_label}..."})

                self._mlx_state = backend_mlx.load_model(model_id, quantize=quantize)
                self._active_backend = "mlx"
            except Exception as e:
                logger.warning(f"MLX backend failed for {model_id}, falling back: {e}")

        # Try Core ML second (SD/SDXL with cached conversion)
        if self._active_backend is None and self._use_coreml(model_id):
            try:
                from flopsy import backend_coreml
                if on_progress:
                    on_progress({"stage": "loading",
                                 "message": "Loading via Core ML..."})
                self._coreml_state = backend_coreml.load_model(model_id, on_progress=on_progress)
                self._active_backend = "coreml"
            except Exception as e:
                logger.warning(f"Core ML failed for {model_id}, falling back to Diffusers: {e}")

        # Diffusers fallback
        if self._active_backend is None:
            if not Path(model_path).exists():
                raise ValueError(
                    f"Model {model_id} is not downloaded. "
                    f"Expected at: {self.models_dir / model_id.replace('/', '--')}"
                )

            # Reject pre-quantized models that need custom loaders
            quant_config = Path(model_path) / "quantize_config.json"
            if quant_config.exists():
                try:
                    qc = json.loads(quant_config.read_text())
                    bits = qc.get("quantization", {}).get("bits", "?")
                except (json.JSONDecodeError, OSError):
                    bits = "?"
                raise ValueError(
                    f"This model uses {bits}-bit quantized weights that Flopsy can't load. "
                    f"Try a standard (non-quantized) version of this model instead."
                )

            from flopsy import backend_diffusers

            pipeline_type = self._detect_pipeline_type(model_id)

            # Verify diffusers supports ZImagePipeline before attempting load
            if pipeline_type == "zimage":
                try:
                    from diffusers import ZImagePipeline  # noqa: F401
                except ImportError:
                    raise ValueError(
                        "Z Image Turbo requires a recent diffusers version with ZImagePipeline support. "
                        "Run: pip install --upgrade diffusers"
                    )

            is_single = backend_diffusers._is_single_file_checkpoint(model_path)

            if on_progress:
                on_progress({"stage": "loading", "message": f"Loading {model_id}..."})

            # Use live available memory, not boot-time profile.
            # On unified memory (MPS), what's "available" changes with
            # Chrome tabs, other apps, etc.  Same approach as MLX backend's
            # choose_quantization().
            import psutil
            available_mb = psutil.virtual_memory().available // (1024 * 1024)

            self._diff_state = backend_diffusers.load_model(
                model_id=model_id,
                model_path=model_path,
                device=self._device,
                dtype=self._dtype,
                vram_mb=available_mb,
                pipeline_type=pipeline_type,
                is_single_file=is_single,
            )
            self._active_backend = "diffusers"

        self._current_model_id = model_id

        if on_progress:
            on_progress({"stage": "ready", "message": "Model loaded and ready"})

        return {"backend": self._active_backend, "status": "loaded"}

    def generate(self, request: GenerationRequest, step_callback=None) -> GenerationResult:
        """Generate image via active backend, save to gallery."""
        import torch

        # Memory check before generation -- unload post-processing models if tight
        # Always unload post-processing models before generation.
        # On unified memory (MPS), psutil can't see Metal allocations,
        # so the old 6GB threshold was unreliable.  These models are
        # lazy-loaded on demand, so the only cost is a reload on next enhance.
        if self._upscaler_state:
            logger.info("Unloading upscaler before generation")
            self.unload_upscaler()
        if self._face_restore_state:
            logger.info("Unloading face restorer before generation")
            self.unload_face_restorer()

        if self._current_model_id != request.model_id:
            self.load_model(request.model_id)

        # Resolve perf preset into concrete params
        self._resolve_preset(request)

        # Fast-gen override: force guidance_scale=0, drop negative prompt
        model_meta = self._get_featured_model_meta(request.model_id)
        is_fast_gen = getattr(model_meta, 'fast_gen', False) if model_meta else False

        if is_fast_gen or self._lcm_active:
            request.guidance_scale = 0.0
            request.negative_prompt = ""
            # Pipeline-type-aware step clamp: zimage uses 9 steps (8 DiT forwards).
            # Use detected pipeline type (from state or arch field), not just featured meta.
            pipeline_type = (
                self.get_pipeline_type()
                or self._detect_pipeline_type(request.model_id)
            )
            max_fast_steps = 9 if pipeline_type == "zimage" else 8
            if request.steps > max_fast_steps:
                logger.info(f"Fast-gen model: clamping steps from {request.steps} to {max_fast_steps}")
                request.steps = max_fast_steps

        # Clamp resolution to safe limits for this model type
        limits = self.get_resolution_limits(request.model_id)
        max_px = limits["max"]
        clamped = False
        if request.width > max_px:
            logger.warning(f"Width {request.width} exceeds max {max_px} for model, clamping")
            request.width = max_px
            clamped = True
        if request.height > max_px:
            logger.warning(f"Height {request.height} exceeds max {max_px} for model, clamping")
            request.height = max_px
            clamped = True
        if clamped:
            logger.info(f"Clamped resolution to {request.width}x{request.height}")

        seed = request.seed if request.seed is not None else (
            torch.randint(0, 2**32 - 1, (1,)).item()
        )

        # Variable pre-pass must precede wildcard expansion so the wildcard
        # pass can pick from each variable's values.
        original_prompt = request.prompt
        if self._library and ("$" in request.prompt or "$" in (request.negative_prompt or "")):
            variables = self._library.snapshot()
            pins = request.pins or {}
            request.prompt = expand_prompt_variables(request.prompt, variables, pins=pins)
            if request.negative_prompt:
                request.negative_prompt = expand_prompt_variables(request.negative_prompt, variables, pins=pins)

        # Wildcards keyed on the resolved seed so remixes reproduce the same picks.
        # Negative prompt uses a decorrelated stream so it doesn't mirror positive picks.
        request.prompt = expand_prompt_wildcards(request.prompt, seed)
        if request.negative_prompt:
            request.negative_prompt = expand_prompt_wildcards(request.negative_prompt, seed ^ 0x5AFE)
        if request.prompt != original_prompt:
            logger.info(f"Expanded prompt: {original_prompt!r} -> {request.prompt!r}")

        # Dispatch to active backend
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
        elif self._active_backend == "coreml":
            from flopsy import backend_coreml
            image, metrics = backend_coreml.generate(
                state=self._coreml_state,
                prompt=request.prompt,
                negative_prompt=request.negative_prompt,
                width=request.width,
                height=request.height,
                steps=request.steps,
                guidance_scale=request.guidance_scale,
                seed=seed,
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

        # Save to gallery (skip for benchmarks/tests)
        gallery_id = ""
        if request.save_to_gallery:
            gallery_id = self._save_to_gallery(image, request, seed, metrics)

        # Auto-upscale as a follow-up step (generation result is already saved)
        if request.save_to_gallery and request.auto_upscale and request.auto_upscale in (2, 4):
            try:
                upscale_result = self.upscale_image(
                    image, scale=request.auto_upscale, model=request.upscaler_model
                )
                import uuid as _uuid
                short_id = _uuid.uuid4().hex[:6]
                gallery_path = self.gallery_dir / f"{gallery_id}.png"
                upscaled_path = gallery_path.parent / f"{gallery_path.stem}_upscaled_{request.auto_upscale}x_{short_id}.png"
                upscale_result.image.save(str(upscaled_path))
                logger.info(f"Auto-upscaled to {upscale_result.upscaled_size} in {upscale_result.time_seconds}s")
            except Exception as e:
                logger.error(f"Auto-upscale failed: {e}")

        # Only encode to base64 if not saved to gallery (legacy REST path).
        # The job queue path only needs gallery_id — base64 encoding a multi-MB
        # PNG just to discard it wastes CPU and memory.
        image_b64 = ""
        if not request.save_to_gallery:
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            image_b64 = base64.b64encode(buffer.getvalue()).decode("utf-8")
            del buffer

        del image

        import gc
        gc.collect()

        return GenerationResult(
            image_base64=image_b64,
            seed_used=seed,
            time_seconds=metrics.time_seconds,
            model_id=request.model_id,
            gallery_id=gallery_id,
            iterations_per_second=metrics.iterations_per_second,
            peak_memory_mb=metrics.peak_memory_mb,
            backend_name=metrics.backend_name,
        )

    def unload(self) -> None:
        """Unload whichever backend is active."""
        if self._active_backend == "diffusers" and self._diff_state:
            from flopsy import backend_diffusers
            backend_diffusers.unload(self._diff_state)
            self._diff_state = None
        elif self._active_backend == "coreml" and self._coreml_state:
            from flopsy import backend_coreml
            backend_coreml.unload(self._coreml_state)
            self._coreml_state = None
        elif self._active_backend == "mlx" and self._mlx_state:
            from flopsy import backend_mlx
            backend_mlx.unload(self._mlx_state)
            self._mlx_state = None
        self._active_backend = None
        self._current_model_id = None
        self._lcm_active = False

    # ------------------------------------------------------------------
    # Optimization profile API (used by benchmark harness + future UI)
    # ------------------------------------------------------------------

    def _resolve_preset(self, request: GenerationRequest) -> None:
        """Expand perf_preset into concrete DeepCache/ToMe params on the request."""
        if not request.perf_preset:
            return
        preset = PERF_PRESETS.get(request.perf_preset)
        if not preset:
            logger.warning(f"Unknown perf_preset '{request.perf_preset}', ignoring")
            return
        request.deepcache_interval = preset["deepcache_interval"]
        request.tome_ratio = preset["tome_ratio"]

    def set_optimization_profile(self, opts: str) -> list[str]:
        """Toggle optimizations to match a named profile.

        Args:
            opts: "none", "deepcache", "tome", "deepcache+tome", or "current".

        Returns:
            List of currently active optimization names after applying.
        """
        if opts == "current":
            return self.get_active_optimizations()

        if self._active_backend != "diffusers" or self._diff_state is None:
            logger.warning("set_optimization_profile: no Diffusers model loaded, skipping")
            return []

        from flopsy import backend_diffusers
        state = self._diff_state

        # 1. Disable everything — clean slate
        backend_diffusers._disable_deepcache(state)
        backend_diffusers._remove_tome(state)
        if self._lcm_active:
            self.disable_lcm()

        # 2. Enable what the profile asks for
        if "deepcache" in opts:
            backend_diffusers._apply_deepcache(state, cache_interval=3)
        if "tome" in opts:
            backend_diffusers._apply_tome(state, ratio=0.4)
        if "lcm" in opts:
            self.enable_lcm()

        active = self.get_active_optimizations()
        logger.info(f"Optimization profile applied: requested='{opts}', active={active}")
        return active

    def get_active_optimizations(self) -> list[str]:
        """Return list of currently active optimization names."""
        active = []
        if self._diff_state is not None:
            if self._diff_state.deepcache_helper is not None:
                active.append("deepcache")
            if self._diff_state.tome_applied:
                active.append("tome")
        if self._lcm_active:
            active.append("lcm")
        return active or ["none"]

    def get_pipeline_type(self) -> str | None:
        """Return the pipeline type of the loaded model."""
        if self._diff_state is not None:
            return self._diff_state.pipeline_type
        if self._coreml_state is not None:
            return self._coreml_state.pipeline_type
        return None

    # ------------------------------------------------------------------
    # Upscaler + Face Restore
    # ------------------------------------------------------------------

    def load_upscaler(
        self,
        model: str = "realesrgan-x4plus",
        tile_size: int = 400,
    ) -> dict:
        """Load an upscaler model. Lazy -- only loads when first needed."""
        from flopsy.upscaler import UpscalerModel, load_upscaler

        model_key = UpscalerModel(model)

        # Already loaded?
        if self._upscaler_state and self._upscaler_state.model_key == model_key:
            return {"status": "already_loaded", "model": model}

        # Unload previous upscaler if different model
        if self._upscaler_state:
            from flopsy.upscaler import unload
            unload(self._upscaler_state)
            self._upscaler_state = None

        self._upscaler_state = load_upscaler(model_key, tile_size=tile_size)
        return {"status": "loaded", "model": model}

    def upscale_image(
        self,
        image,
        scale: int = 4,
        model: str = "realesrgan-x4plus",
    ):
        """Upscale an image. Loads the upscaler model on-demand if needed."""
        # Lazy load
        if not self._upscaler_state or self._upscaler_state.model_key.value != model:
            self.load_upscaler(model)

        from flopsy.upscaler import upscale
        return upscale(self._upscaler_state, image, scale=scale)

    def unload_upscaler(self) -> None:
        """Explicitly unload the upscaler to free memory."""
        if self._upscaler_state:
            from flopsy.upscaler import unload
            unload(self._upscaler_state)
            self._upscaler_state = None

    def load_face_restorer(self, model: str = "gfpgan-v1.4") -> dict:
        """Load a face restoration model."""
        from flopsy.face_restore import FaceRestoreModel, load_face_restorer

        model_key = FaceRestoreModel(model)

        if self._face_restore_state and self._face_restore_state.model_key == model_key:
            return {"status": "already_loaded", "model": model}

        if self._face_restore_state:
            from flopsy.face_restore import unload_face_restorer
            unload_face_restorer(self._face_restore_state)
            self._face_restore_state = None

        self._face_restore_state = load_face_restorer(model_key)
        return {"status": "loaded", "model": model}

    def restore_faces(
        self,
        image,
        model: str = "gfpgan-v1.4",
        only_center_face: bool = False,
        weight: float = 0.5,
        use_bg_upsampler: bool = True,
    ):
        """Restore faces in an image. Loads model on-demand if needed."""
        if not self._face_restore_state or self._face_restore_state.model_key.value != model:
            self.load_face_restorer(model)

        # Set bg_upsampler at enhance-time to avoid stale references
        bg_upsampler = None
        if use_bg_upsampler and self._upscaler_state and hasattr(self._upscaler_state.upsampler, 'enhance'):
            bg_upsampler = self._upscaler_state.upsampler
        self._face_restore_state.restorer.bg_upsampler = bg_upsampler

        from flopsy.face_restore import restore_faces
        return restore_faces(
            self._face_restore_state, image,
            only_center_face=only_center_face, weight=weight,
        )

    def unload_face_restorer(self) -> None:
        """Explicitly unload face restorer to free memory."""
        if self._face_restore_state:
            from flopsy.face_restore import unload_face_restorer
            unload_face_restorer(self._face_restore_state)
            self._face_restore_state = None

    def check_enhance_memory(self, need_face: bool, need_upscale: bool) -> None:
        """Raise if insufficient memory for the enhance pipeline."""
        import psutil
        available_gb = psutil.virtual_memory().available / (1024**3)
        needed_gb = 1.0  # base safety margin
        if need_face and not self._face_restore_state:
            needed_gb += 0.5
        if need_upscale and not self._upscaler_state:
            needed_gb += 0.2
        if available_gb < needed_gb:
            raise RuntimeError(
                f"Insufficient memory for enhance pipeline: {available_gb:.1f}GB available, "
                f"~{needed_gb:.1f}GB needed. Try closing other apps or unloading the diffusion model."
            )

    def _save_to_gallery(self, image, request: GenerationRequest, seed: int, metrics: BackendMetrics) -> str:
        """Save image + metadata JSON to gallery directory."""
        gallery_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
        img_path = self.gallery_dir / f"{gallery_id}.png"
        meta_path = self.gallery_dir / f"{gallery_id}.json"

        # Save PNG
        img_path.write_bytes(self._image_to_png_bytes(image))

        # Save metadata
        meta_path.write_text(json.dumps({
            "id": gallery_id,
            "prompt": request.prompt,
            "negative_prompt": request.negative_prompt,
            "model_id": request.model_id,
            "width": request.width,
            "height": request.height,
            "steps": request.steps,
            "guidance_scale": request.guidance_scale,
            "seed": seed,
            "time_seconds": metrics.time_seconds,
            "iterations_per_second": metrics.iterations_per_second,
            "peak_memory_mb": metrics.peak_memory_mb,
            "backend_name": metrics.backend_name,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }, indent=2))

        logger.info(f"Saved to gallery: {gallery_id}")
        return gallery_id

    @staticmethod
    def _image_to_png_bytes(image) -> bytes:
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()
