"""Upscale queue job handler."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

from flopsy.job_queue import Job


class UpscaleJobHandler:
    """Executes queued image upscale jobs."""

    def __init__(self, engine, gpu_executor: ThreadPoolExecutor, gallery) -> None:
        self.engine = engine
        self.gallery = gallery
        self._gpu_executor = gpu_executor

    async def handle(
        self,
        job: Job,
        loop: asyncio.AbstractEventLoop,
    ) -> None:
        """Execute an upscale job."""
        from PIL import Image as PILImage

        p = job.params
        gallery_id = p["gallery_id"]
        src = self.gallery.resolve_image_path(gallery_id)
        img = PILImage.open(src).convert("RGB")

        result = await loop.run_in_executor(
            self._gpu_executor,
            lambda: self.engine.upscale_image(
                img,
                scale=p.get("scale", 4),
                model=p.get("model", "realesrgan-x4plus"),
            ),
        )

        scale = p.get("scale", 4)
        saved = self.gallery.save_postprocess(
            image=result.image,
            source_gallery_id=gallery_id,
            operation=f"upscale-{scale}x",
            filename_suffix=f"upscaled_{scale}x",
            extra_meta={
                "time_seconds": result.time_seconds,
                "upscale_model": result.model_name,
                "upscale_scale": result.scale_factor,
            },
        )

        job.result = {
            "gallery_id": saved.gallery_id,
            "output_path": str(saved.image_path),
            "original_size": list(result.original_size),
            "upscaled_size": list(result.upscaled_size),
            "scale_factor": result.scale_factor,
            "model": result.model_name,
            "time_seconds": result.time_seconds,
        }
