"""
Inference engine.

Owns backend state, model loading, and raw generation dispatch. Generation
policy, prompt expansion, persistence, and follow-up orchestration live in
generation_orchestrator.py.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from dataclasses import dataclass
from typing import Any

from flopsy.hardware import SystemProfile, Accelerator, detect_hardware
from flopsy.gallery_service import GalleryService
from flopsy.model_policy import (
    RESOLUTION_LIMITS as RESOLUTION_LIMITS,
    detect_pipeline_type,
    get_resolution_limits_for_pipeline,
    resolve_perf_preset,
)
from flopsy.utils import safe_model_name

logger = logging.getLogger(__name__)

# MLX backend availability (only on Apple Silicon with mflux installed)
try:
    from flopsy import backend_mlx

    backend_mlx_available = backend_mlx.is_available()
except ImportError:
    backend_mlx_available = False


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
    deepcache_interval: int | None = None  # None = use load-time default (3)
    tome_ratio: float | None = None  # None = use load-time default (0.4)
    perf_preset: str | None = None  # "quality", "balanced", "speed", "maximum"
    # Auto-upscale after generation (optional)
    auto_upscale: int | None = None  # None = off, 2 or 4 = scale factor
    upscaler_model: str = "realesrgan-x4plus"
    # Skip gallery save (for benchmarks/tests)
    save_to_gallery: bool = True


@dataclass
class GenerationResult:
    image_base64: str  # PNG encoded as base64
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


@dataclass
class RawGenerationResult:
    """Image and backend metrics returned by raw inference dispatch."""

    image: Any
    metrics: BackendMetrics


class InferenceEngine:
    """
    Backend owner for model loading and raw image generation.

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
        self.models_dir = (
            Path(models_dir) if models_dir else Path.home() / ".flopsy" / "models"
        )
        self.gallery_dir = (
            Path(gallery_dir) if gallery_dir else Path.home() / ".flopsy" / "gallery"
        )
        self.gallery_dir.mkdir(parents=True, exist_ok=True)
        self.gallery = GalleryService(self.gallery_dir)

        # Backend state — only one loaded at a time
        self._mlx_state = None
        self._coreml_state = None
        self._diff_state = None
        self._active_backend: str | None = None  # "mlx", "coreml", or "diffusers"
        self._current_model_id: str | None = None
        self._lcm_active: bool = False
        self._upscaler_state = None  # UpscalerState | None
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
            nested_diffusers = local_path / "diffusers"
            if (
                not (local_path / "model_index.json").exists()
                and (nested_diffusers / "model_index.json").exists()
            ):
                logger.info(f"Using nested Diffusers model: {nested_diffusers}")
                return str(nested_diffusers)
            logger.info(f"Using local model: {local_path}")
            return str(local_path)
        return model_id

    def get_resolution_limits(self, model_id: str) -> dict:
        """Return {native, max} resolution limits for a model."""
        ptype = self._detect_pipeline_type(model_id)
        return get_resolution_limits_for_pipeline(ptype)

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
        return detect_pipeline_type(model_id, self._resolve_model_path(model_id))

    def _get_featured_model_meta(self, model_id: str):
        """Look up featured model metadata, or None.

        Accepts HF form (`org/repo`) or safe-name form (`org--repo`).
        """
        try:
            from flopsy.sources import FEATURED_MODELS

            mid_safe = safe_model_name(model_id)
            for fm in FEATURED_MODELS:
                if fm.id == model_id or safe_model_name(fm.id) == mid_safe:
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
        if model_meta and getattr(model_meta, "fast_gen", False):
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
                    on_progress(
                        {"stage": "loading", "message": f"Loading via MLX{q_label}..."}
                    )

                self._mlx_state = backend_mlx.load_model(model_id, quantize=quantize)
                self._active_backend = "mlx"
            except Exception as e:
                logger.warning(f"MLX backend failed for {model_id}, falling back: {e}")

        # Try Core ML second (SD/SDXL with cached conversion)
        if self._active_backend is None and self._use_coreml(model_id):
            try:
                from flopsy import backend_coreml

                if on_progress:
                    on_progress(
                        {"stage": "loading", "message": "Loading via Core ML..."}
                    )
                self._coreml_state = backend_coreml.load_model(
                    model_id, on_progress=on_progress
                )
                self._active_backend = "coreml"
            except Exception as e:
                logger.warning(
                    f"Core ML failed for {model_id}, falling back to Diffusers: {e}"
                )

        # Diffusers fallback
        if self._active_backend is None:
            if not Path(model_path).exists():
                raise ValueError(
                    f"Model {model_id} is not downloaded. "
                    f"Expected at: {self.models_dir / safe_model_name(model_id)}"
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

    def generate(
        self, request: GenerationRequest, step_callback=None
    ) -> GenerationResult:
        """Compatibility entrypoint for full generation orchestration."""
        from flopsy.generation_orchestrator import GenerationOrchestrator

        return GenerationOrchestrator(self).generate(
            request,
            step_callback=step_callback,
        )

    def prepare_generation_backend(self, model_id: str) -> None:
        """Unload post-processors and ensure the requested generator is loaded."""
        # On unified memory (MPS), psutil can't see Metal allocations reliably.
        # These models are lazy-loaded, so unloading here only costs a reload on
        # the next enhance or auto-upscale action.
        if self._upscaler_state:
            logger.info("Unloading upscaler before generation")
            self.unload_upscaler()
        if self._face_restore_state:
            logger.info("Unloading face restorer before generation")
            self.unload_face_restorer()

        if self._current_model_id != model_id:
            self.load_model(model_id)

    def generate_raw(
        self,
        request: GenerationRequest,
        *,
        seed: int,
        step_callback=None,
    ) -> RawGenerationResult:
        """Generate an image through the active backend without orchestration."""
        self.prepare_generation_backend(request.model_id)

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

        return RawGenerationResult(image=image, metrics=metrics)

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
        resolve_perf_preset(request)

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
            logger.warning(
                "set_optimization_profile: no Diffusers model loaded, skipping"
            )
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
        logger.info(
            f"Optimization profile applied: requested='{opts}', active={active}"
        )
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
        if (
            not self._face_restore_state
            or self._face_restore_state.model_key.value != model
        ):
            self.load_face_restorer(model)

        # Set bg_upsampler at enhance-time to avoid stale references
        bg_upsampler = None
        if (
            use_bg_upsampler
            and self._upscaler_state
            and hasattr(self._upscaler_state.upsampler, "enhance")
        ):
            bg_upsampler = self._upscaler_state.upsampler
        self._face_restore_state.restorer.bg_upsampler = bg_upsampler

        from flopsy.face_restore import restore_faces

        return restore_faces(
            self._face_restore_state,
            image,
            only_center_face=only_center_face,
            weight=weight,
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

    @staticmethod
    def _image_to_png_bytes(image) -> bytes:
        return GalleryService.image_to_png_bytes(image)
