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

logger = logging.getLogger(__name__)

# Resolution limits per pipeline type.
# native = what the model was trained on (best quality).
# max    = hard ceiling — requesting above this is clamped to prevent OOM.
RESOLUTION_LIMITS = {
    "sd":   {"native": 512,  "max": 768},
    "sdxl": {"native": 1024, "max": 1536},
    "sd3":  {"native": 1024, "max": 1536},
    "flux": {"native": 1024, "max": 1536},
}

# MLX backend availability (only on Apple Silicon with mflux installed)
try:
    from flopsy import backend_mlx
    backend_mlx_available = backend_mlx.is_available()
except ImportError:
    backend_mlx_available = False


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
        self._diff_state = None
        self._active_backend: str | None = None  # "mlx" or "diffusers"
        self._current_model_id: str | None = None

        self._device = self._resolve_device()
        self._dtype = self._resolve_dtype()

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
        safe_name = model_id.replace("/", "--").replace(":", "--")
        local_path = self.models_dir / safe_name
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

    def _detect_pipeline_type(self, model_id: str) -> str:
        """Detect model architecture: "sd", "sdxl", "sd3", "flux"."""
        # 1. Check local model_index.json first (most reliable)
        local_path = self._resolve_model_path(model_id)
        index_path = Path(local_path) / "model_index.json"
        if index_path.exists():
            try:
                config = json.loads(index_path.read_text())
                cls = config.get("_class_name", "")
                if "Flux" in cls:
                    return "flux"
                if "XL" in cls or "SDXL" in cls:
                    return "sdxl"
                if "SD3" in cls:
                    return "sd3"
                return "sd"
            except (json.JSONDecodeError, OSError):
                pass  # fall through to heuristic

        # 2. Check featured models registry (arch field is authoritative)
        try:
            from flopsy.sources import FEATURED_MODELS
            for fm in FEATURED_MODELS:
                if fm.id == model_id and hasattr(fm, "arch") and fm.arch:
                    return fm.arch
        except ImportError:
            pass

        # 3. Heuristic from model ID (careful with false positives)
        mid = model_id.lower()
        if "flux" in mid:
            return "flux"
        if "sdxl" in mid or mid.endswith("-xl") or "/xl-" in mid or "-xl-" in mid:
            return "sdxl"
        if "sd3" in mid or "stable-diffusion-3" in mid:
            return "sd3"
        return "sd"

    def load_model(self, model_id: str, on_progress=None) -> dict:
        """Load model via appropriate backend."""
        if self._current_model_id == model_id:
            return {"backend": self._active_backend, "status": "already_loaded"}

        self.unload()
        model_path = self._resolve_model_path(model_id)
        fallback_used = False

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
                logger.warning(f"MLX backend failed for {model_id}, falling back to Diffusers: {e}")
                fallback_used = True

        if not self._use_mlx(model_id) or fallback_used:
            # Diffusers path — model must be downloaded locally
            if not Path(model_path).exists():
                raise ValueError(
                    f"Model {model_id} is not downloaded. "
                    f"Expected at: {self.models_dir / model_id.replace('/', '--')}"
                )
            from flopsy import backend_diffusers

            pipeline_type = self._detect_pipeline_type(model_id)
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

        if self._current_model_id != request.model_id:
            self.load_model(request.model_id)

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

        # Save to gallery
        gallery_id = self._save_to_gallery(image, request, seed, metrics)

        # Encode to base64
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        image_b64 = base64.b64encode(buffer.getvalue()).decode("utf-8")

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
        elif self._active_backend == "mlx" and self._mlx_state:
            from flopsy import backend_mlx
            backend_mlx.unload(self._mlx_state)
            self._mlx_state = None
        self._active_backend = None
        self._current_model_id = None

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
