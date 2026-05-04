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
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)

JobHandler = Callable[["Job", asyncio.AbstractEventLoop], Awaitable[None]]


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
# Queue Manager
# ---------------------------------------------------------------------------

class QueueManager:
    """Manages the job queue, worker lifecycle, and WebSocket broadcasting."""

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
        self._handlers: dict[JobType, JobHandler] = {}
        from flopsy.job_handlers import register_default_job_handlers
        self._default_handlers = register_default_job_handlers(
            self, self.engine, self._gpu_executor,
        )

    @property
    def cancel_events(self) -> dict[str, asyncio.Event]:
        """Cancellation signals keyed by job ID for concrete handlers."""
        return self._cancel_events

    async def broadcast_job_event(self, job: Job, event: str) -> None:
        """Broadcast a job event for registered handlers."""
        await self._broadcast(job, event=event)

    def set_llm_server(self, llm_server) -> None:
        """Register the LLM server for GPU sharing coordination."""
        self._llm_server = llm_server

    def register_handler(self, job_type: JobType, handler: JobHandler) -> None:
        """Register the executor for a queue job type."""
        self._handlers[job_type] = handler

    async def _ensure_chat_model_unloaded(self) -> None:
        """Unload any active chat model before GPU work to free VRAM."""
        if self._llm_server is None:
            return
        if not self._llm_server.is_running or not self._llm_server.loaded_model:
            return

        model_name = self._llm_server.loaded_model
        logger.info("Unloading chat model %s before GPU job", model_name)
        await self._llm_server.unload_model()
        logger.info("Chat model unloaded")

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
                handler = self._handlers.get(job.type)
                if handler is None:
                    raise ValueError(f"Unknown job type: {job.type}")
                await handler(job, loop)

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
