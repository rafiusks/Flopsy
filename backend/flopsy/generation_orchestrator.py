"""High-level generation orchestration outside the inference engine."""

from __future__ import annotations

import base64
import gc
import io
import logging
from pathlib import Path
from typing import Any

from flopsy.engine import GenerationRequest, GenerationResult
from flopsy.model_policy import (
    apply_fast_generation_policy,
    clamp_resolution,
    resolve_perf_preset,
)
from flopsy.prompt_service import expand_generation_prompts

logger = logging.getLogger(__name__)


class GenerationPersistenceService:
    """Persists generated images and encodes legacy inline results."""

    def __init__(self, gallery) -> None:
        self.gallery = gallery

    def save_generation(self, image: Any, request: GenerationRequest, seed: int, metrics) -> str:
        gallery_id = self.gallery.save_generation(image, request, seed, metrics)
        logger.info("Saved to gallery: %s", gallery_id)
        return gallery_id

    @staticmethod
    def encode_image_base64(image: Any) -> str:
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return base64.b64encode(buffer.getvalue()).decode("utf-8")


class AutoUpscaleService:
    """Runs optional generation follow-up upscaling."""

    def __init__(self, engine, gallery_dir: str | Path) -> None:
        self.engine = engine
        self.gallery_dir = Path(gallery_dir)

    def maybe_run(self, image: Any, request: GenerationRequest, gallery_id: str) -> None:
        if not request.save_to_gallery:
            return
        if request.auto_upscale not in (2, 4):
            return

        try:
            upscale_result = self.engine.upscale_image(
                image,
                scale=request.auto_upscale,
                model=request.upscaler_model,
            )
            import uuid as _uuid
            short_id = _uuid.uuid4().hex[:6]
            gallery_path = self.gallery_dir / f"{gallery_id}.png"
            upscaled_path = (
                gallery_path.parent
                / f"{gallery_path.stem}_upscaled_{request.auto_upscale}x_{short_id}.png"
            )
            upscale_result.image.save(str(upscaled_path))
            logger.info(
                "Auto-upscaled to %s in %ss",
                upscale_result.upscaled_size,
                upscale_result.time_seconds,
            )
        except Exception as e:
            logger.error("Auto-upscale failed: %s", e)


class GenerationOrchestrator:
    """Coordinates policy, prompt expansion, persistence, and raw inference."""

    def __init__(self, engine) -> None:
        self.engine = engine
        self.persistence = GenerationPersistenceService(engine.gallery)
        self.auto_upscale = AutoUpscaleService(engine, engine.gallery_dir)

    def generate(
        self,
        request: GenerationRequest,
        step_callback=None,
    ) -> GenerationResult:
        self.engine.prepare_generation_backend(request.model_id)
        self._apply_policy(request)

        seed = self._resolve_seed(request)
        self._expand_prompts(request, seed)

        raw = self.engine.generate_raw(
            request,
            seed=seed,
            step_callback=step_callback,
        )

        gallery_id = ""
        if request.save_to_gallery:
            gallery_id = self.persistence.save_generation(
                raw.image,
                request,
                seed,
                raw.metrics,
            )

        self.auto_upscale.maybe_run(raw.image, request, gallery_id)

        image_b64 = ""
        if not request.save_to_gallery:
            image_b64 = self.persistence.encode_image_base64(raw.image)

        del raw.image
        gc.collect()

        return GenerationResult(
            image_base64=image_b64,
            seed_used=seed,
            time_seconds=raw.metrics.time_seconds,
            model_id=request.model_id,
            gallery_id=gallery_id,
            iterations_per_second=raw.metrics.iterations_per_second,
            peak_memory_mb=raw.metrics.peak_memory_mb,
            backend_name=raw.metrics.backend_name,
        )

    def _apply_policy(self, request: GenerationRequest) -> None:
        resolve_perf_preset(request)

        model_meta = self.engine._get_featured_model_meta(request.model_id)
        is_fast_gen = getattr(model_meta, "fast_gen", False) if model_meta else False
        pipeline_type = (
            self.engine.get_pipeline_type()
            or self.engine._detect_pipeline_type(request.model_id)
        )
        apply_fast_generation_policy(
            request,
            is_fast_gen=is_fast_gen,
            lcm_active=self.engine.lcm_active,
            pipeline_type=pipeline_type,
        )
        clamp_resolution(request, self.engine.get_resolution_limits(request.model_id))

    @staticmethod
    def _resolve_seed(request: GenerationRequest) -> int:
        if request.seed is not None:
            return request.seed

        import torch
        return torch.randint(0, 2**32 - 1, (1,)).item()

    def _expand_prompts(self, request: GenerationRequest, seed: int) -> None:
        original_prompt = request.prompt
        library = getattr(self.engine, "_library", None)
        variables = library.snapshot() if library else None
        request.prompt, request.negative_prompt = expand_generation_prompts(
            request.prompt,
            request.negative_prompt,
            variables=variables,
            pins=request.pins,
            seed=seed,
        )
        if request.prompt != original_prompt:
            logger.info(
                "Expanded prompt: %r -> %r",
                original_prompt,
                request.prompt,
            )
