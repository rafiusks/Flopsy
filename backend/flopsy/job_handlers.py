"""Queue job handler registry."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

from flopsy.enhance_job_handler import EnhanceJobHandler
from flopsy.face_restore_job_handler import FaceRestoreJobHandler
from flopsy.gallery_service import GalleryService
from flopsy.generation_job_handler import (
    BroadcastJobEvent,
    GenerationJobHandler,
    PREVIEW_BROADCAST_INTERVAL,
)
from flopsy.job_queue import JobType
from flopsy.upscale_job_handler import UpscaleJobHandler

__all__ = [
    "BroadcastJobEvent",
    "PREVIEW_BROADCAST_INTERVAL",
    "QueueJobHandlers",
    "register_default_job_handlers",
]


def register_default_job_handlers(
    queue_mgr,
    engine,
    gpu_executor: ThreadPoolExecutor,
) -> "QueueJobHandlers":
    """Register the default concrete handlers on a queue manager."""
    handlers = QueueJobHandlers(
        engine=engine,
        gpu_executor=gpu_executor,
        cancel_events=queue_mgr.cancel_events,
        broadcast=queue_mgr.broadcast_job_event,
    )
    queue_mgr.register_handler(JobType.GENERATE, handlers.generate)
    queue_mgr.register_handler(JobType.UPSCALE, handlers.upscale)
    queue_mgr.register_handler(JobType.FACE_RESTORE, handlers.face_restore)
    queue_mgr.register_handler(JobType.ENHANCE, handlers.enhance)
    return handlers


class QueueJobHandlers:
    """Default typed queue job handler collection."""

    def __init__(
        self,
        engine,
        gpu_executor: ThreadPoolExecutor,
        cancel_events: dict[str, asyncio.Event],
        broadcast: BroadcastJobEvent,
    ) -> None:
        self.engine = engine
        self.gallery = getattr(engine, "gallery", None) or GalleryService(
            engine.gallery_dir
        )
        self.generation = GenerationJobHandler(
            engine=engine,
            gpu_executor=gpu_executor,
            cancel_events=cancel_events,
            broadcast=broadcast,
        )
        self.upscaler = UpscaleJobHandler(engine, gpu_executor, self.gallery)
        self.face_restorer = FaceRestoreJobHandler(engine, gpu_executor, self.gallery)
        self.enhancer = EnhanceJobHandler(engine, gpu_executor, self.gallery)

        self.generate = self.generation.handle
        self.upscale = self.upscaler.handle
        self.face_restore = self.face_restorer.handle
        self.enhance = self.enhancer.handle
