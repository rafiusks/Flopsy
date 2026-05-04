"""Face restore queue job handler."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

from flopsy.job_queue import Job


class FaceRestoreJobHandler:
    """Executes queued face restoration jobs."""

    def __init__(self, engine, gpu_executor: ThreadPoolExecutor, gallery) -> None:
        self.engine = engine
        self.gallery = gallery
        self._gpu_executor = gpu_executor

    async def handle(
        self,
        job: Job,
        loop: asyncio.AbstractEventLoop,
    ) -> None:
        """Execute a face restore job."""
        from PIL import Image as PILImage

        p = job.params
        gallery_id = p["gallery_id"]
        src = self.gallery.resolve_image_path(gallery_id)
        img = PILImage.open(src).convert("RGB")

        result = await loop.run_in_executor(
            self._gpu_executor,
            lambda: self.engine.restore_faces(
                img,
                model=p.get("model", "gfpgan-v1.4"),
                only_center_face=p.get("only_center_face", False),
                weight=p.get("weight", 0.5),
            ),
        )

        saved = self.gallery.save_postprocess(
            image=result.image,
            source_gallery_id=gallery_id,
            operation="face-restore",
            filename_suffix="facefix",
            extra_meta={
                "time_seconds": result.time_seconds,
                "face_model": result.model_name,
                "faces_detected": result.num_faces_detected,
                "faces_restored": result.num_faces_restored,
            },
        )

        job.result = {
            "gallery_id": saved.gallery_id,
            "output_path": str(saved.image_path),
            "original_size": list(result.original_size),
            "output_size": list(result.output_size),
            "num_faces_detected": result.num_faces_detected,
            "num_faces_restored": result.num_faces_restored,
            "model": result.model_name,
            "time_seconds": result.time_seconds,
        }
