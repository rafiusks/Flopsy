"""
Unified job queue for all GPU-bound operations.

Replaces the global inference_lock with a structured queue that processes
jobs sequentially via a single worker coroutine. Jobs are persisted to
SQLite for history and crash recovery.
"""

from __future__ import annotations

__all__ = [
    "Job", "JobType", "JobStatus", "QueueManager",
]

import asyncio
import json
import logging
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_GALLERY_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")


class JobType(str, Enum):
    GENERATE = "generate"
    UPSCALE = "upscale"
    FACE_RESTORE = "face_restore"
    ENHANCE = "enhance"


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class Job:
    """A single queued job."""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    type: JobType = JobType.GENERATE
    status: JobStatus = JobStatus.QUEUED
    params: dict[str, Any] = field(default_factory=dict)

    # Populated during execution
    result: dict[str, Any] | None = None
    error: str | None = None

    # Timing
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    started_at: datetime | None = None
    completed_at: datetime | None = None

    # Progress (for generation jobs)
    current_step: int = 0
    total_steps: int = 0
    preview_b64: str | None = None

    # Priority: lower = higher priority
    priority: int = 10

    @property
    def time_seconds(self) -> float | None:
        if self.started_at and self.completed_at:
            return round((self.completed_at - self.started_at).total_seconds(), 2)
        return None

    def to_dict(self) -> dict[str, Any]:
        """Serialize for WebSocket broadcast and API responses."""
        return {
            "id": self.id,
            "type": self.type.value,
            "status": self.status.value,
            "params": self.params,
            "result": self.result,
            "error": self.error,
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "current_step": self.current_step,
            "total_steps": self.total_steps,
            "preview_b64": self.preview_b64,
            "priority": self.priority,
            "time_seconds": self.time_seconds,
        }


# ---------------------------------------------------------------------------
# Gallery helpers (avoid importing HTTP-specific code from server.py)
# ---------------------------------------------------------------------------

def _resolve_gallery_path(gallery_dir: Path, gallery_id: str) -> Path:
    """Resolve a gallery_id to an image path. Raises ValueError on bad input."""
    if not _GALLERY_ID_RE.match(gallery_id):
        raise ValueError(f"Invalid gallery ID: {gallery_id}")
    img_path = gallery_dir / f"{gallery_id}.png"
    if not img_path.exists():
        raise FileNotFoundError(f"Gallery image not found: {gallery_id}")
    return img_path


def _save_postprocess_meta(
    image, output_path: Path, gallery_dir: Path,
    source_gallery_id: str, operation: str, extra_meta: dict,
) -> str:
    """Create gallery metadata JSON for a post-processed image."""
    gallery_id = output_path.stem
    meta_path = output_path.with_suffix(".json")

    source_meta_path = gallery_dir / f"{source_gallery_id}.json"
    source_meta = {}
    if source_meta_path.exists():
        try:
            source_meta = json.loads(source_meta_path.read_text())
        except Exception:
            pass

    meta = {
        "id": gallery_id,
        "prompt": source_meta.get("prompt", ""),
        "negative_prompt": source_meta.get("negative_prompt", ""),
        "model_id": source_meta.get("model_id", ""),
        "width": image.size[0],
        "height": image.size[1],
        "steps": source_meta.get("steps", 0),
        "guidance_scale": source_meta.get("guidance_scale", 0),
        "seed": source_meta.get("seed", 0),
        "time_seconds": extra_meta.get("time_seconds", 0),
        "iterations_per_second": 0,
        "peak_memory_mb": 0,
        "backend_name": operation,
        "source_id": source_gallery_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        **extra_meta,
    }
    meta_path.write_text(json.dumps(meta, indent=2))
    return gallery_id


# ---------------------------------------------------------------------------
# Queue Manager
# ---------------------------------------------------------------------------

class QueueManager:
    """Manages the job queue, worker lifecycle, and WebSocket broadcasting."""

    PREVIEW_BROADCAST_INTERVAL = 5

    def __init__(
        self,
        engine,
        store,
        max_queue_size: int = 50,
    ):
        self.engine = engine
        self.store = store
        self._queue: asyncio.PriorityQueue = asyncio.PriorityQueue(
            maxsize=max_queue_size,
        )
        self._jobs: dict[str, Job] = {}
        self._worker_task: asyncio.Task | None = None
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._completion_events: dict[str, asyncio.Event] = {}
        self._ws_clients: set[asyncio.Queue] = set()
        self._background_tasks: set[asyncio.Task] = set()
        self._shutting_down = False

        # Dedicated single-thread executor for GPU work.
        # Prevents concurrent GPU access if legacy endpoints and
        # the queue worker both call run_in_executor.
        self._gpu_executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="gpu",
        )

        self._llm_server = None

    def set_llm_server(self, llm_server) -> None:
        """Register the LLM server for GPU sharing coordination."""
        self._llm_server = llm_server

    async def _ensure_chat_model_unloaded(self) -> None:
        """Unload any active chat model before GPU work to free VRAM."""
        if self._llm_server is None:
            return
        if not self._llm_server.is_running or not self._llm_server.loaded_model:
            return

        model_name = self._llm_server.loaded_model
        logger.info("Unloading chat model %s before GPU job", model_name)
        await self._llm_server.unload_model()

        # Poll until model is actually unloaded (up to 10s)
        for _ in range(20):
            if not self._llm_server.loaded_model:
                logger.info("Chat model unloaded successfully")
                return
            await asyncio.sleep(0.5)

        logger.warning("Chat model may not have fully unloaded after 10s")

    # ── Lifecycle ──────────────────────────────────────────────────

    async def start(self) -> None:
        """Start the queue worker. Call once at app startup."""
        self.store.recover_crashed_jobs()
        self._worker_task = asyncio.create_task(self._worker_loop())
        logger.info("Queue worker started")

    async def shutdown(self) -> None:
        """Graceful shutdown: finish current job, cancel queued jobs."""
        self._shutting_down = True
        if self._worker_task:
            await self._queue.put((-1, "", None))
            await self._worker_task
        self._gpu_executor.shutdown(wait=False)
        logger.info("Queue worker stopped")

    # ── Submit & Cancel ────────────────────────────────────────────

    async def submit(
        self,
        job_type: JobType,
        params: dict[str, Any],
        priority: int = 10,
    ) -> Job:
        """Submit a new job to the queue. Returns immediately with job ID."""
        job = Job(type=job_type, params=params, priority=priority)
        self._jobs[job.id] = job
        self._cancel_events[job.id] = asyncio.Event()

        self.store.save_job(job)

        try:
            self._queue.put_nowait(
                (job.priority, job.created_at.isoformat(), job.id)
            )
        except asyncio.QueueFull:
            self._jobs.pop(job.id, None)
            self._cancel_events.pop(job.id, None)
            job.status = JobStatus.FAILED
            job.error = "Queue is full — try again later"
            job.completed_at = datetime.now(timezone.utc)
            self.store.save_job(job)
            raise ValueError(
                "Queue is full (max 50 jobs). Cancel or wait for jobs to complete."
            )

        logger.info(f"Job {job.id} ({job.type.value}) queued (priority={priority})")
        await self._broadcast(job, event="queued")
        return job

    async def cancel(self, job_id: str) -> bool:
        """Cancel a queued or running job."""
        job = self._jobs.get(job_id)
        if not job:
            return False

        if job.status == JobStatus.QUEUED:
            job.status = JobStatus.CANCELLED
            job.completed_at = datetime.now(timezone.utc)
            self.store.save_job(job)
            await self._broadcast(job, event="cancelled")
            logger.info(f"Job {job.id} cancelled (was queued)")
            return True

        if job.status == JobStatus.RUNNING:
            event = self._cancel_events.get(job_id)
            if event:
                event.set()
                return True

        return False

    def get_job(self, job_id: str) -> Job | None:
        """Get a job by ID (in-memory lookup)."""
        return self._jobs.get(job_id)

    def get_queue_snapshot(self) -> list[dict]:
        """Return all active jobs (queued + running) for UI display."""
        active = [
            j.to_dict() for j in self._jobs.values()
            if j.status in (JobStatus.QUEUED, JobStatus.RUNNING)
        ]
        active.sort(key=lambda j: (
            0 if j["status"] == "running" else 1,
            j["priority"],
            j["created_at"],
        ))
        return active

    def get_history(self, limit: int = 50) -> list[dict]:
        """Return recent completed/failed/cancelled jobs from SQLite."""
        return self.store.get_recent_jobs(limit=limit)

    async def wait_for_job(self, job_id: str, timeout: float = 600) -> Job:
        """Wait for a job to reach terminal state. For REST endpoints that
        need synchronous results. Raises TimeoutError if exceeded."""
        event = self._completion_events.get(job_id)
        if not event:
            event = asyncio.Event()
            self._completion_events[job_id] = event

        job = self._jobs.get(job_id)
        # Already terminal
        if job and job.status in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED):
            return job

        await asyncio.wait_for(event.wait(), timeout=timeout)
        return self._jobs.get(job_id)

    # ── Worker Loop ────────────────────────────────────────────────

    async def _worker_loop(self) -> None:
        """Single worker that processes jobs sequentially."""
        from flopsy.engine import GenerationCancelled

        loop = asyncio.get_running_loop()

        while True:
            priority, created_at, job_id = await self._queue.get()

            # Shutdown sentinel
            if job_id is None:
                break

            job = self._jobs.get(job_id)
            if not job or job.status == JobStatus.CANCELLED:
                self._queue.task_done()
                continue

            # Execute the job
            job.status = JobStatus.RUNNING
            job.started_at = datetime.now(timezone.utc)
            self.store.save_job(job)
            await self._broadcast(job, event="started")

            try:
                await self._ensure_chat_model_unloaded()
                if job.type == JobType.GENERATE:
                    await self._run_generate(job, loop)
                elif job.type == JobType.UPSCALE:
                    await self._run_upscale(job, loop)
                elif job.type == JobType.FACE_RESTORE:
                    await self._run_face_restore(job, loop)
                elif job.type == JobType.ENHANCE:
                    await self._run_enhance(job, loop)
                else:
                    raise ValueError(f"Unknown job type: {job.type}")

                job.status = JobStatus.COMPLETED
                job.completed_at = datetime.now(timezone.utc)
                self.store.save_job(job)
                await self._broadcast(job, event="completed")
                logger.info(
                    f"Job {job.id} ({job.type.value}) completed in "
                    f"{job.time_seconds}s"
                )

            except GenerationCancelled:
                job.status = JobStatus.CANCELLED
                job.completed_at = datetime.now(timezone.utc)
                self.store.save_job(job)
                await self._broadcast(job, event="cancelled")
                logger.info(f"Job {job.id} cancelled during execution")

            except Exception as e:
                job.status = JobStatus.FAILED
                job.error = str(e)
                job.completed_at = datetime.now(timezone.utc)
                self.store.save_job(job)
                await self._broadcast(job, event="failed")
                logger.error(f"Job {job.id} failed: {e}", exc_info=True)

            finally:
                self._cancel_events.pop(job_id, None)
                self._queue.task_done()

                # Signal any waiters (e.g. REST endpoints awaiting completion)
                completion = self._completion_events.pop(job_id, None)
                if completion:
                    completion.set()

                if job.status in (
                    JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED
                ):
                    async def _deferred_cleanup(jid: str):
                        await asyncio.sleep(30)
                        self._jobs.pop(jid, None)

                    task = asyncio.create_task(_deferred_cleanup(job_id))
                    self._background_tasks.add(task)
                    task.add_done_callback(self._background_tasks.discard)

    # ── Job Executors ──────────────────────────────────────────────

    async def _run_generate(
        self, job: Job, loop: asyncio.AbstractEventLoop,
    ) -> None:
        """Execute a generation job with step-by-step progress broadcasting."""
        from flopsy.engine import GenerationRequest, GenerationCancelled

        cancel_event = self._cancel_events.get(job.id)

        def step_callback(current_step, total_steps, preview_image=None):
            if cancel_event and cancel_event.is_set():
                raise GenerationCancelled()

            job.current_step = current_step
            job.total_steps = total_steps

            include_preview = (
                preview_image is not None
                and (current_step % QueueManager.PREVIEW_BROADCAST_INTERVAL == 0
                     or current_step == total_steps)
            )

            if include_preview:
                import io
                import base64
                buf = io.BytesIO()
                preview_image.save(buf, format="JPEG", quality=50)
                job.preview_b64 = base64.b64encode(buf.getvalue()).decode()

            loop.call_soon_threadsafe(
                lambda: asyncio.ensure_future(
                    self._broadcast(job, event="step")
                )
            )

        req = GenerationRequest(**job.params)
        result = await loop.run_in_executor(
            self._gpu_executor,
            lambda: self.engine.generate(req, step_callback=step_callback),
        )

        # Clear preview to free memory — final result uses gallery image URL
        job.preview_b64 = None

        job.result = {
            "gallery_id": result.gallery_id,
            "image_url": f"/api/gallery/{result.gallery_id}/image",
            "seed_used": result.seed_used,
            "time_seconds": result.time_seconds,
            "iterations_per_second": result.iterations_per_second,
            "peak_memory_mb": result.peak_memory_mb,
            "backend_name": result.backend_name,
        }

    async def _run_upscale(
        self, job: Job, loop: asyncio.AbstractEventLoop,
    ) -> None:
        """Execute an upscale job."""
        from PIL import Image as PILImage

        p = job.params
        gallery_id = p["gallery_id"]
        gallery_dir = self.engine.gallery_dir
        src = _resolve_gallery_path(gallery_dir, gallery_id)
        img = PILImage.open(src).convert("RGB")

        result = await loop.run_in_executor(
            self._gpu_executor,
            lambda: self.engine.upscale_image(
                img,
                scale=p.get("scale", 4),
                model=p.get("model", "realesrgan-x4plus"),
            ),
        )

        import uuid as _uuid
        short_id = _uuid.uuid4().hex[:6]
        scale = p.get("scale", 4)
        output_path = gallery_dir / f"{src.stem}_upscaled_{scale}x_{short_id}.png"
        result.image.save(str(output_path))

        _save_postprocess_meta(
            result.image, output_path, gallery_dir, gallery_id,
            f"upscale-{scale}x", {
                "time_seconds": result.time_seconds,
                "upscale_model": result.model_name,
                "upscale_scale": result.scale_factor,
            },
        )

        job.result = {
            "gallery_id": output_path.stem,
            "output_path": str(output_path),
            "original_size": list(result.original_size),
            "upscaled_size": list(result.upscaled_size),
            "scale_factor": result.scale_factor,
            "model": result.model_name,
            "time_seconds": result.time_seconds,
        }

    async def _run_face_restore(
        self, job: Job, loop: asyncio.AbstractEventLoop,
    ) -> None:
        """Execute a face restore job."""
        from PIL import Image as PILImage

        p = job.params
        gallery_id = p["gallery_id"]
        gallery_dir = self.engine.gallery_dir
        src = _resolve_gallery_path(gallery_dir, gallery_id)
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

        import uuid as _uuid
        short_id = _uuid.uuid4().hex[:6]
        output_path = gallery_dir / f"{src.stem}_facefix_{short_id}.png"
        result.image.save(str(output_path))

        _save_postprocess_meta(
            result.image, output_path, gallery_dir, gallery_id,
            "face-restore", {
                "time_seconds": result.time_seconds,
                "face_model": result.model_name,
                "faces_detected": result.num_faces_detected,
                "faces_restored": result.num_faces_restored,
            },
        )

        job.result = {
            "gallery_id": output_path.stem,
            "output_path": str(output_path),
            "original_size": list(result.original_size),
            "output_size": list(result.output_size),
            "num_faces_detected": result.num_faces_detected,
            "num_faces_restored": result.num_faces_restored,
            "model": result.model_name,
            "time_seconds": result.time_seconds,
        }

    async def _run_enhance(
        self, job: Job, loop: asyncio.AbstractEventLoop,
    ) -> None:
        """Execute a one-click enhance job (face-restore → upscale)."""
        from functools import partial
        from PIL import Image as PILImage

        p = job.params
        gallery_id = p["gallery_id"]
        gallery_dir = self.engine.gallery_dir
        src = _resolve_gallery_path(gallery_dir, gallery_id)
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

        # Step 1: Face restore at native resolution
        if not skip_face:
            face_fn = partial(
                self.engine.restore_faces, img,
                model=p.get("face_model", "gfpgan-v1.4"),
                only_center_face=p.get("only_center_face", False),
                weight=p.get("face_weight", 0.5),
                use_bg_upsampler=False,
            )
            face_result = await loop.run_in_executor(
                self._gpu_executor, face_fn,
            )
            img = face_result.image
            faces_restored = face_result.num_faces_restored
            face_time = face_result.time_seconds
            face_model_used = face_result.model_name

        # Step 2: Upscale
        if not skip_upscale:
            upscale_fn = partial(
                self.engine.upscale_image, img,
                scale=p.get("scale", 4),
                model=p.get("upscaler_model", "realesrgan-x4plus"),
            )
            upscale_result = await loop.run_in_executor(
                self._gpu_executor, upscale_fn,
            )
            img = upscale_result.image
            upscale_time = upscale_result.time_seconds
            upscaler_model_used = upscale_result.model_name

        total_time = round(time.perf_counter() - total_start, 2)

        import uuid as _uuid
        short_id = _uuid.uuid4().hex[:6]
        output_path = gallery_dir / f"{src.stem}_enhanced_{short_id}.png"
        img.save(str(output_path))

        _save_postprocess_meta(
            img, output_path, gallery_dir, gallery_id,
            "enhance", {
                "time_seconds": total_time,
                "faces_restored": faces_restored,
                "face_restore_time": face_time,
                "upscale_time": upscale_time,
                "face_model": face_model_used,
                "upscaler_model": upscaler_model_used,
            },
        )

        job.result = {
            "gallery_id": output_path.stem,
            "output_path": str(output_path),
            "original_size": list(original_size),
            "output_size": list(img.size),
            "faces_restored": faces_restored,
            "face_restore_time": face_time,
            "upscale_time": upscale_time,
            "total_time": total_time,
            "face_model_used": face_model_used,
            "upscaler_model_used": upscaler_model_used,
        }

    # ── WebSocket Broadcasting ─────────────────────────────────────

    def register_ws_client(self, client_queue: asyncio.Queue) -> None:
        """Register a WebSocket client to receive broadcasts."""
        self._ws_clients.add(client_queue)

    def unregister_ws_client(self, client_queue: asyncio.Queue) -> None:
        """Unregister a disconnected WebSocket client."""
        self._ws_clients.discard(client_queue)

    async def _broadcast(self, job: Job, event: str) -> None:
        """Send a job status update to all connected WebSocket clients."""
        message = {
            "event": event,
            "job": job.to_dict(),
        }
        dead_clients = []
        for client_q in self._ws_clients:
            try:
                client_q.put_nowait(message)
            except asyncio.QueueFull:
                logger.warning("WebSocket client queue full, dropping message")
            except Exception:
                dead_clients.append(client_q)
        for dead in dead_clients:
            self._ws_clients.discard(dead)
