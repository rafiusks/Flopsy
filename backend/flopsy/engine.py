"""
Inference engine — loads models and generates images.

Wraps HuggingFace diffusers with sensible defaults and automatic
memory optimizations based on the detected hardware.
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


@dataclass
class BackendMetrics:
    """Metrics returned by a backend after generation."""
    time_seconds: float
    iterations_per_second: float
    peak_memory_mb: int
    backend_name: str  # "mflux", "mflux-q4", "diffusers-cuda", "diffusers-mps"


class InferenceEngine:
    """
    Manages model loading, memory optimization, and image generation.

    The engine automatically applies optimizations based on detected hardware:
    - Attention slicing for low VRAM
    - VAE slicing for large images
    - CPU offloading when VRAM is tight
    - Float16 when supported
    """

    def __init__(self, profile: SystemProfile | None = None, cache_dir: str | None = None,
                 models_dir: str | None = None, gallery_dir: str | None = None):
        self.profile = profile or detect_hardware()
        self.cache_dir = cache_dir
        self.models_dir = Path(models_dir) if models_dir else Path.home() / ".flopsy" / "models"
        self.gallery_dir = Path(gallery_dir) if gallery_dir else Path.home() / ".flopsy" / "gallery"
        self.gallery_dir.mkdir(parents=True, exist_ok=True)
        self._pipeline = None
        self._current_model_id: str | None = None
        self._pipeline_type: str = "unknown"  # "sd", "sdxl", "flux", "unknown"
        self._device = self._resolve_device()
        self._dtype = self._resolve_dtype()

    def _resolve_device(self) -> str:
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

    def _detect_variant(self, path: str) -> str | None:
        """Detect if a local model uses fp16 variant filenames."""
        p = Path(path)
        if not p.is_dir():
            return None
        # Check any subdirectory for fp16 weight files
        if any(p.rglob("*.fp16.safetensors")) or any(p.rglob("*.fp16.bin")):
            return "fp16"
        return None

    def _is_single_file_checkpoint(self, path: str) -> bool:
        """Check if path is a single-file checkpoint (Civitai style) vs diffusers pipeline."""
        p = Path(path)
        if not p.is_dir():
            return False
        has_pipeline_config = (p / "model_index.json").exists() or (p / "config.json").exists()
        has_safetensors = any(p.glob("*.safetensors"))
        return has_safetensors and not has_pipeline_config

    def _load_single_file(self, checkpoint_dir: str):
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
                checkpoint, torch_dtype=self._dtype
            )
        except Exception:
            logger.info("SDXL load failed, trying SD 1.5 pipeline")
            return StableDiffusionPipeline.from_single_file(
                checkpoint, torch_dtype=self._dtype
            )

    def load_model(self, model_id: str, on_progress: callable = None) -> None:
        """
        Load a diffusion model with automatic optimizations.

        Applies memory optimizations based on available VRAM:
        - > 12GB: No special optimizations needed
        - 8-12GB: Enable attention slicing
        - 4-8GB: Enable attention slicing + VAE slicing
        - < 4GB: Enable sequential CPU offloading
        """
        import torch
        from diffusers import AutoPipelineForText2Image

        if self._current_model_id == model_id and self._pipeline is not None:
            logger.info(f"Model {model_id} already loaded, skipping")
            return

        # Resolve local path (pre-downloaded models in ~/.flopsy/models/)
        model_source = self._resolve_model_path(model_id)

        logger.info(f"Loading model: {model_source} on {self._device} ({self._dtype})")

        if on_progress:
            on_progress({"stage": "loading", "message": f"Loading {model_id}..."})

        if self._is_single_file_checkpoint(model_source):
            self._pipeline = self._load_single_file(model_source)
        else:
            variant = self._detect_variant(model_source)
            load_kwargs = {
                "torch_dtype": self._dtype,
                "cache_dir": self.cache_dir,
                "safety_checker": None,
                "requires_safety_checker": False,
            }
            if variant:
                load_kwargs["variant"] = variant
                logger.info(f"Detected {variant} variant weights")
            self._pipeline = AutoPipelineForText2Image.from_pretrained(
                model_source, **load_kwargs,
            )

        # Apply memory optimizations based on available VRAM
        vram = self.profile.best_vram_mb

        if vram < 4000 or self._device == "cpu":
            logger.info("Low VRAM detected — enabling sequential CPU offloading")
            self._pipeline.enable_sequential_cpu_offload()
        else:
            self._pipeline = self._pipeline.to(self._device)

            if vram < 8000:
                logger.info("Moderate VRAM — enabling attention slicing + VAE slicing")
                self._pipeline.enable_attention_slicing()
                self._pipeline.enable_vae_slicing()
            elif vram < 12000:
                logger.info("Good VRAM — enabling attention slicing")
                self._pipeline.enable_attention_slicing()
            else:
                logger.info("Plenty of VRAM — no memory optimizations needed")

        self._current_model_id = model_id

        # Detect pipeline type for generation arg adjustments
        pipeline_class = type(self._pipeline).__name__
        if "Flux" in pipeline_class:
            self._pipeline_type = "flux"
        elif "XL" in pipeline_class or "SDXL" in pipeline_class:
            self._pipeline_type = "sdxl"
        else:
            self._pipeline_type = "sd"
        logger.info(f"Pipeline type: {self._pipeline_type} ({pipeline_class})")

        if on_progress:
            on_progress({"stage": "ready", "message": "Model loaded and ready"})

    def generate(self, request: GenerationRequest) -> GenerationResult:
        """Generate an image from a text prompt."""
        import torch
        import time

        if self._pipeline is None or self._current_model_id != request.model_id:
            self.load_model(request.model_id)

        # Determine seed
        seed = request.seed if request.seed is not None else torch.randint(0, 2**32 - 1, (1,)).item()
        generator = torch.Generator(device="cpu").manual_seed(seed)

        logger.info(f"Generating: '{request.prompt[:80]}...' | {request.width}x{request.height} | {request.steps} steps | seed={seed}")

        start = time.perf_counter()

        # Build pipeline args based on model type
        pipe_kwargs = {
            "prompt": request.prompt,
            "width": request.width,
            "height": request.height,
            "num_inference_steps": request.steps,
            "generator": generator,
        }

        if self._pipeline_type == "flux":
            # FLUX doesn't use negative_prompt or guidance_scale the same way
            # FLUX.1-schnell uses guidance_scale=0, dev uses 3.5
            pipe_kwargs["guidance_scale"] = 0.0 if "schnell" in (self._current_model_id or "").lower() else 3.5
        else:
            # Standard SD / SDXL
            pipe_kwargs["negative_prompt"] = request.negative_prompt or None
            pipe_kwargs["guidance_scale"] = request.guidance_scale

        result = self._pipeline(**pipe_kwargs)

        elapsed = time.perf_counter() - start
        image = result.images[0]

        # Encode to base64 PNG
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        png_bytes = buffer.getvalue()
        image_b64 = base64.b64encode(png_bytes).decode("utf-8")

        elapsed = round(elapsed, 2)
        logger.info(f"Generation complete in {elapsed}s")

        # Save to gallery
        gallery_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
        img_path = self.gallery_dir / f"{gallery_id}.png"
        meta_path = self.gallery_dir / f"{gallery_id}.json"

        img_path.write_bytes(png_bytes)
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
            "time_seconds": elapsed,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }, indent=2))

        logger.info(f"Saved to gallery: {gallery_id}")

        return GenerationResult(
            image_base64=image_b64,
            seed_used=seed,
            time_seconds=elapsed,
            model_id=request.model_id,
            gallery_id=gallery_id,
        )

    def unload(self) -> None:
        """Free GPU memory by unloading the current model."""
        import torch
        self._pipeline = None
        self._current_model_id = None
        if self._device == "cuda":
            torch.cuda.empty_cache()
        logger.info("Model unloaded, memory freed")
