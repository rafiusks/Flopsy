"""One-click enhance queue job handler."""

from __future__ import annotations

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial

from flopsy.job_queue import Job


class EnhanceJobHandler:
    """Executes queued enhance jobs."""

    def __init__(self, engine, gpu_executor: ThreadPoolExecutor, gallery) -> None:
        self.engine = engine
        self.gallery = gallery
        self._gpu_executor = gpu_executor

    async def handle(
        self,
        job: Job,
        loop: asyncio.AbstractEventLoop,
    ) -> None:
        """Execute a one-click enhance job: face restore, then upscale."""
        from PIL import Image as PILImage

        p = job.params
        gallery_id = p["gallery_id"]
        src = self.gallery.resolve_image_path(gallery_id)
        img = PILImage.open(src).convert("RGB")
        original_size = img.size
        total_start = time.perf_counter()

        faces_restored = 0
        face_time = None
        upscale_time = None
        face_model_used = None
        upscaler_model_used = None

        skip_face = p.get("skip_face_restore", False)
        skip_upscale = p.get("skip_upscale", False)

        if not skip_face:
            face_fn = partial(
                self.engine.restore_faces,
                img,
                model=p.get("face_model", "gfpgan-v1.4"),
                only_center_face=p.get("only_center_face", False),
                weight=p.get("face_weight", 0.5),
                use_bg_upsampler=False,
            )
            face_result = await loop.run_in_executor(self._gpu_executor, face_fn)
            img = face_result.image
            faces_restored = face_result.num_faces_restored
            face_time = face_result.time_seconds
            face_model_used = face_result.model_name

        if not skip_upscale:
            upscale_fn = partial(
                self.engine.upscale_image,
                img,
                scale=p.get("scale", 4),
                model=p.get("upscaler_model", "realesrgan-x4plus"),
            )
            upscale_result = await loop.run_in_executor(self._gpu_executor, upscale_fn)
            img = upscale_result.image
            upscale_time = upscale_result.time_seconds
            upscaler_model_used = upscale_result.model_name

        total_time = round(time.perf_counter() - total_start, 2)
        saved = self.gallery.save_postprocess(
            image=img,
            source_gallery_id=gallery_id,
            operation="enhance",
            filename_suffix="enhanced",
            extra_meta={
                "time_seconds": total_time,
                "faces_restored": faces_restored,
                "face_restore_time": face_time,
                "upscale_time": upscale_time,
                "face_model": face_model_used,
                "upscaler_model": upscaler_model_used,
            },
        )

        job.result = {
            "gallery_id": saved.gallery_id,
            "output_path": str(saved.image_path),
            "original_size": list(original_size),
            "output_size": list(img.size),
            "faces_restored": faces_restored,
            "face_restore_time": face_time,
            "upscale_time": upscale_time,
            "total_time": total_time,
            "face_model_used": face_model_used,
            "upscaler_model_used": upscaler_model_used,
        }
