"""Generation queue job handler."""

from __future__ import annotations

import asyncio
import base64
import io
from concurrent.futures import ThreadPoolExecutor
from typing import Awaitable, Callable

from flopsy.generation_job_service import GenerationJobService
from flopsy.job_queue import Job

PREVIEW_BROADCAST_INTERVAL = 5
BroadcastJobEvent = Callable[[Job, str], Awaitable[None]]


class GenerationJobHandler:
    """Executes queued image generation jobs."""

    def __init__(
        self,
        engine,
        gpu_executor: ThreadPoolExecutor,
        cancel_events: dict[str, asyncio.Event],
        broadcast: BroadcastJobEvent,
    ) -> None:
        self.engine = engine
        self.service = GenerationJobService(engine)
        self._gpu_executor = gpu_executor
        self._cancel_events = cancel_events
        self._broadcast = broadcast

    async def handle(
        self,
        job: Job,
        loop: asyncio.AbstractEventLoop,
    ) -> None:
        """Execute a generation job with step-by-step progress broadcasting."""
        from flopsy.engine import GenerationCancelled

        cancel_event = self._cancel_events.get(job.id)

        def step_callback(current_step, total_steps, preview_image=None):
            if cancel_event and cancel_event.is_set():
                raise GenerationCancelled()

            job.current_step = current_step
            job.total_steps = total_steps

            include_preview = (
                preview_image is not None
                and (
                    current_step % PREVIEW_BROADCAST_INTERVAL == 0
                    or current_step == total_steps
                )
            )

            if include_preview:
                buf = io.BytesIO()
                preview_image.save(buf, format="JPEG", quality=50)
                job.preview_b64 = base64.b64encode(buf.getvalue()).decode()

            loop.call_soon_threadsafe(
                lambda: asyncio.ensure_future(self._broadcast(job, "step"))
            )

        result = await loop.run_in_executor(
            self._gpu_executor,
            lambda: self.service.run(job.params, step_callback=step_callback),
        )

        job.preview_b64 = None
        job.result = result.to_dict()
